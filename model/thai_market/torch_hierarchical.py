"""
PyTorch Hierarchical Partial-Pooling Multi-Quantile Network (P10, P50, P90)
for Multi-Language Pokémon TCG Forecasting (EN / JP / TH).

Architecture highlights:
  - Shared global representation trunk trained jointly across EN + JP + TH.
  - Learnable `language` embedding + FiLM (Feature-wise Linear Modulation) layer
    so Thai cards borrow statistical strength from global data while adapting to
    Thai-specific dynamics.
  - Dedicated Thai Residual Adapter head regularized by Hierarchical L2 Shrinkage
    (pulling Thai-specific parameters toward zero when data is sparse).
  - Mathematically guaranteed non-crossing quantiles (q10 <= q50 <= q90) via
    delta-softplus parameterization trained jointly with Composite Pinball Loss.
"""

from __future__ import annotations

from typing import Dict, Tuple

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, TensorDataset


class HierarchicalMultiQuantileNet(nn.Module):
    def __init__(
        self,
        num_features: int,
        num_languages: int = 3,
        lang_emb_dim: int = 16,
        hidden_dim: int = 128,
        dropout: float = 0.15,
    ):
        super().__init__()
        self.lang_emb = nn.Embedding(num_languages, lang_emb_dim)

        self.input_proj = nn.Sequential(
            nn.LayerNorm(num_features),
            nn.Linear(num_features, hidden_dim),
            nn.SiLU(),
            nn.Dropout(dropout),
        )
        # FiLM conditioning from language embedding
        self.film_gamma = nn.Linear(lang_emb_dim, hidden_dim)
        self.film_beta = nn.Linear(lang_emb_dim, hidden_dim)

        self.trunk = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.SiLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.SiLU(),
        )

        # Shared global quantile head: outputs (q50, raw_delta_lo, raw_delta_hi)
        self.global_head = nn.Linear(hidden_dim // 2, 3)

        # Thai-specific residual adapter (initialized near 0 for hierarchical partial pooling)
        self.thai_adapter = nn.Sequential(
            nn.Linear(hidden_dim // 2, 32),
            nn.SiLU(),
            nn.Linear(32, 3),
        )
        nn.init.zeros_(self.thai_adapter[-1].weight)
        nn.init.zeros_(self.thai_adapter[-1].bias)

    def forward(self, x_num: torch.Tensor, lang_ids: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        e = self.lang_emb(lang_ids)
        h = self.input_proj(x_num)
        gamma = 1.0 + 0.25 * torch.tanh(self.film_gamma(e))
        beta = self.film_beta(e)
        h = h * gamma + beta
        z = self.trunk(h)

        out = self.global_head(z)
        # Apply Thai residual adapter only for language_id == 2 (TH)
        is_th = (lang_ids == 2).float().unsqueeze(-1)
        out = out + is_th * self.thai_adapter(z)

        q50 = out[:, 0]
        d_lo = F.softplus(out[:, 1]) + 0.005
        d_hi = F.softplus(out[:, 2]) + 0.005
        q10 = q50 - d_lo
        q90 = q50 + d_hi
        return q10, q50, q90

    def thai_adapter_l2_penalty(self) -> torch.Tensor:
        return sum(torch.sum(p ** 2) for p in self.thai_adapter.parameters())


def composite_pinball_loss(
    y: torch.Tensor,
    q10: torch.Tensor,
    q50: torch.Tensor,
    q90: torch.Tensor,
    weights: torch.Tensor,
) -> torch.Tensor:
    def _pb(target: torch.Tensor, pred: torch.Tensor, alpha: float) -> torch.Tensor:
        diff = target - pred
        return torch.maximum(alpha * diff, (alpha - 1.0) * diff)

    loss_vec = (_pb(y, q10, 0.10) + _pb(y, q50, 0.50) + _pb(y, q90, 0.90)) / 3.0
    return torch.sum(loss_vec * weights) / (torch.sum(weights) + 1e-8)


class TorchQuantileTrainer:
    """Clean scikit-learn-style wrapper for training & predicting with HierarchicalMultiQuantileNet."""

    def __init__(
        self,
        hidden_dim: int = 128,
        lr: float = 1.5e-3,
        batch_size: int = 512,
        epochs: int = 25,
        pool_lambda: float = 1e-3,
        seed: int = 42,
    ):
        self.hidden_dim = hidden_dim
        self.lr = lr
        self.batch_size = batch_size
        self.epochs = epochs
        self.pool_lambda = pool_lambda
        self.seed = seed
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.mean_: np.ndarray | None = None
        self.std_: np.ndarray | None = None
        self.model_: HierarchicalMultiQuantileNet | None = None

    def _preprocess(self, X: np.ndarray, fit: bool = False) -> np.ndarray:
        X_clean = np.where(np.isfinite(X), X, np.nan)
        miss_mask = np.isnan(X_clean).astype(np.float32)
        if fit:
            self.mean_ = np.nanmean(X_clean, axis=0)
            self.mean_ = np.where(np.isfinite(self.mean_), self.mean_, 0.0)
            filled = np.where(np.isnan(X_clean), self.mean_, X_clean)
            self.std_ = np.std(filled, axis=0)
            self.std_ = np.where(self.std_ > 1e-6, self.std_, 1.0)
        filled = np.where(np.isnan(X_clean), self.mean_, X_clean)
        normed = np.clip((filled - self.mean_) / self.std_, -8.0, 8.0).astype(np.float32)
        # Concatenate binary missingness mask so FiLM Net knows when JP/EN anchors are missing!
        return np.hstack([normed, miss_mask])

    def fit(
        self,
        X_tr: np.ndarray,
        lang_tr: np.ndarray,
        y_tr: np.ndarray,
        w_tr: np.ndarray,
        X_cal: np.ndarray,
        lang_cal: np.ndarray,
        y_cal: np.ndarray,
    ) -> "TorchQuantileTrainer":
        torch.manual_seed(self.seed)
        np.random.seed(self.seed)

        Xn_tr = self._preprocess(X_tr, fit=True)
        Xn_cal = self._preprocess(X_cal, fit=False)

        ds = TensorDataset(
            torch.from_numpy(Xn_tr),
            torch.from_numpy(lang_tr.astype(np.int64)),
            torch.from_numpy(y_tr.astype(np.float32)),
            torch.from_numpy(w_tr.astype(np.float32)),
        )
        loader = DataLoader(ds, batch_size=self.batch_size, shuffle=True, drop_last=False)

        self.model_ = HierarchicalMultiQuantileNet(
            num_features=Xn_tr.shape[1], hidden_dim=self.hidden_dim
        ).to(self.device)
        opt = torch.optim.AdamW(self.model_.parameters(), lr=self.lr, weight_decay=1e-4)
        sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=self.epochs)

        t_xcal = torch.from_numpy(Xn_cal).to(self.device)
        t_lcal = torch.from_numpy(lang_cal.astype(np.int64)).to(self.device)
        t_ycal = torch.from_numpy(y_cal.astype(np.float32)).to(self.device)
        t_wcal = torch.ones_like(t_ycal)

        best_loss = float("inf")
        best_state = None
        patience_left = 6

        for _ in range(self.epochs):
            self.model_.train()
            for bx, bl, by, bw in loader:
                bx, bl, by, bw = bx.to(self.device), bl.to(self.device), by.to(self.device), bw.to(self.device)
                opt.zero_grad()
                q10, q50, q90 = self.model_(bx, bl)
                loss = composite_pinball_loss(by, q10, q50, q90, bw) + self.pool_lambda * self.model_.thai_adapter_l2_penalty()
                loss.backward()
                torch.nn.utils.clip_grad_norm_(self.model_.parameters(), 2.0)
                opt.step()
            sched.step()

            self.model_.eval()
            with torch.no_grad():
                vq10, vq50, vq90 = self.model_(t_xcal, t_lcal)
                val_loss = float(composite_pinball_loss(t_ycal, vq10, vq50, vq90, t_wcal).item())
            if val_loss < best_loss - 1e-5:
                best_loss = val_loss
                best_state = {k: v.detach().cpu().clone() for k, v in self.model_.state_dict().items()}
                patience_left = 6
            else:
                patience_left -= 1
                if patience_left <= 0:
                    break

        if best_state is not None:
            self.model_.load_state_dict(best_state)
        return self

    def predict(self, X: np.ndarray, lang_ids: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        assert self.model_ is not None
        Xn = self._preprocess(X, fit=False)
        self.model_.eval()
        q10_list, q50_list, q90_list = [], [], []
        with torch.no_grad():
            for i in range(0, len(Xn), 2048):
                bx = torch.from_numpy(Xn[i : i + 2048]).to(self.device)
                bl = torch.from_numpy(lang_ids[i : i + 2048].astype(np.int64)).to(self.device)
                q10, q50, q90 = self.model_(bx, bl)
                q10_list.append(q10.cpu().numpy())
                q50_list.append(q50.cpu().numpy())
                q90_list.append(q90.cpu().numpy())
        return np.concatenate(q10_list), np.concatenate(q50_list), np.concatenate(q90_list)

    def export_checkpoint(self) -> Dict:
        assert self.model_ is not None
        return {
            "state_dict": {k: v.detach().cpu() for k, v in self.model_.state_dict().items()},
            "mean": self.mean_,
            "std": self.std_,
            "hidden_dim": self.hidden_dim,
            "num_features": int(len(self.mean_)),
        }
