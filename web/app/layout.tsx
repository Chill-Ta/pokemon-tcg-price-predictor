import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "คาดการณ์ราคาการ์ดโปเกมอน (USD & บาท) — สูงสุด 5 ปี",
  description:
    "ระบบเช็กราคาล่าสุดและคาดการณ์ราคาการ์ดโปเกมอนล่วงหน้าได้สูงสุด 5 ปี (USD & บาท) พร้อมรองรับเกรด PSA 9/10 และประเมินพอร์ตการ์ดจากไฟล์ CSV",
};

const THEME_INIT_SCRIPT = `
(function() {
  try {
    var saved = localStorage.getItem('pokemon-tcg-theme');
    var prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
    if (saved === 'dark' || (!saved && prefersDark)) {
      document.documentElement.classList.add('dark');
    } else {
      document.documentElement.classList.remove('dark');
    }
  } catch (e) {}
})();
`;

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="th" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body className="min-h-screen">{children}</body>
    </html>
  );
}
