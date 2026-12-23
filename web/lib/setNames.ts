import type { UiLang } from "./i18n";

/**
 * Official English full set names for Japanese Pokémon TCG sets
 * (sourced from TCGCSV Category 85). Always shown in English regardless of UI language.
 */
export const JP_SET_NAMES_EN: Record<string, string> = {
  "M-P": "M-P Promotional Cards",
  M2: "Inferno X",
  M2a: "High Class Pack: MEGA Dream ex",
  M3: "Nihil Zero",
  m1L: "Mega Brave",
  m1S: "Mega Symphonia",
  S5I: "Single Strike Master",
  S5R: "Rapid Strike Master",
  S5a: "Peerless Fighters",
  S6H: "Silver Lance",
  S6K: "Jet-Black Spirit",
  S6a: "Eevee Heroes",
  S7D: "Skyscraping Perfection",
  S7R: "Blue Sky Stream",
  S8: "Fusion Arts",
  S8a: "25th Anniversary Collection",
  "s8a-P": "Promo Card Pack 25th Anniversary Edition",
  S8b: "VMAX Climax",
  S9: "Star Birth",
  S9a: "Battle Region",
  S10D: "Time Gazer",
  S10P: "Space Juggler",
  S10a: "Dark Phantasma",
  S10b: "Pokémon GO",
  S11: "Lost Abyss",
  S11a: "Incandescent Arcana",
  S12: "Paradigm Trigger",
  S12a: "VSTAR Universe",
  SV1S: "Scarlet ex",
  SV1V: "Violet ex",
  SV1a: "Triplet Beat",
  SV2D: "Clay Burst",
  SV2P: "Snow Hazard",
  SV2a: "Pokémon Card 151",
  SV3: "Ruler of the Black Flame",
  SV3a: "Raging Surf",
  SV4K: "Ancient Roar",
  SV4M: "Future Flash",
  SV4a: "Shiny Treasure ex",
  SV5K: "Wild Force",
  SV5M: "Cyber Judge",
  SV5a: "Crimson Haze",
  SV6: "Transformation Mask",
  SV6a: "Night Wanderer",
  SV7: "Stellar Miracle",
  SV7a: "Paradise Dragona",
  SV8: "Super Electric Breaker",
  SV8a: "Terastal Fest ex",
  SV9: "Battle Partners",
  SV9a: "Heat Wave Arena",
  SV10: "The Glory of Team Rocket",
  SVM: "Generations Start Decks",
  svD: "ex Start Decks",
  svK: "Stellar Miracle Deck Build Box",
};

/**
 * Official Thai & English full set names for all 72 Thai Pokémon TCG sets.
 * Thai UI displays Thai full names; English UI displays English full names.
 */
export const THAI_SET_NAMES: Record<string, { th: string; en: string }> = {
  AS1a: { th: "เฟิร์สอิมแพค ชุด A", en: "First Impact (Set A)" },
  AS1b: { th: "เฟิร์สอิมแพค ชุด B", en: "First Impact (Set B)" },
  AS2a: { th: "ปลุกตำนาน ชุด A", en: "Legends Awakened (Set A)" },
  AS2b: { th: "ปลุกตำนาน ชุด B", en: "Legends Awakened (Set B)" },
  AS3a: { th: "เงาอำพราง ชุด A", en: "Hidden Shadow (Set A)" },
  AS3b: { th: "เงาอำพราง ชุด B", en: "Hidden Shadow (Set B)" },
  AS4a: { th: "เทพเวหา ชุด A", en: "Sky Ruler (Set A)" },
  AS4b: { th: "เทพเวหา ชุด B", en: "Sky Ruler (Set B)" },
  AS5a: { th: "ดับเบิ้ลเบิร์ส ชุด A", en: "Double Burst (Set A)" },
  AS5b: { th: "ดับเบิ้ลเบิร์ส ชุด B", en: "Double Burst (Set B)" },
  AS6a: { th: "ศึกตำนาน ชุด A", en: "Legendary Clash (Set A)" },
  AS6b: { th: "ศึกตำนาน ชุด B", en: "Legendary Clash (Set B)" },
  "M-P": { th: "การ์ดโปรโมชัน (เมกะ)", en: "Mega Promotional Cards" },
  MA1: { th: "วิวัฒนาการเมก้า", en: "Mega Evolution" },
  MA2: { th: "อัคคีสีคราม", en: "Indigo Flame" },
  MA3: { th: "วิวัฒนาการเมก้า ดรีม ex", en: "Mega Dream ex" },
  MA4: { th: "วอยด์บลาสต์", en: "Void Blast" },
  MA5: { th: "เงามืดคุกคาม", en: "Looming Shadows" },
  MA6: { th: "30th CELEBRATION", en: "30th Celebration" },
  MA7: { th: "พายุคู่คลื่นพลัง", en: "Twin Storm Surge" },
  MAAF: { th: "Starter Deck ex เมก้าฟุชิกิบานะ", en: "Starter Deck ex Mega Venusaur" },
  MATH: { th: "แท็กติกเด็ค เมก้าซาเมฮาเดอร์ ex", en: "Tactics Deck Mega Sharpedo ex" },
  MATK: { th: "แท็กติกเด็ค เมก้าไคริว ex", en: "Tactics Deck Mega Dragonite ex" },
  MATL: { th: "แท็กติกเด็ค เมก้าลิซาร์ดอน X ex", en: "Tactics Deck Mega Charizard X ex" },
  MATS: { th: "แท็กติกเด็ค เมก้าเซอไนท์ ex", en: "Tactics Deck Mega Gardevoir ex" },
  S5I: { th: "มาสเตอร์จู่โจมครั้งเดียว", en: "Single Strike Master" },
  S5R: { th: "มาสเตอร์จู่โจมต่อเนื่อง", en: "Rapid Strike Master" },
  S5a: { th: "สองยอดนักสู้", en: "Peerless Fighters" },
  S6a: { th: "อีวุยฮีโร", en: "Eevee Heroes" },
  S6h: { th: "หอกหิมะขาว", en: "Silver Lance" },
  S6k: { th: "ภูตทมิฬ", en: "Jet-Black Spirit" },
  S7D: { th: "เพอร์เฟคระฟ้า", en: "Skyscraping Perfection" },
  S7R: { th: "สายน้ำแห่งนภา", en: "Blue Sky Stream" },
  S8: { th: "จู่โจมแบบฟิวชัน", en: "Fusion Arts" },
  "S8a-P": {
    th: "โปรโมการ์ดแพ็ค 25th ANNIVERSARY edition",
    en: "Promo Card Pack 25th Anniversary Edition",
  },
  S8b: { th: "VMAX ไคลแมกซ์", en: "VMAX Climax" },
  S9: { th: "สตาร์เบิร์ท", en: "Star Birth" },
  S9a: { th: "พสุธามหายุทธ", en: "Battle Region" },
  S10D: { th: "เจ้าแห่งกาลเวลา", en: "Time Gazer" },
  S10P: { th: "จอมมายาผ่ามิติ", en: "Space Juggler" },
  S10a: { th: "อันธการลวงตา", en: "Dark Phantasma" },
  S10b: { th: "Pokémon GO", en: "Pokémon GO" },
  S11: { th: "ลอสต์เวิลด์", en: "Lost Abyss" },
  S11a: { th: "อาร์คานาแห่งประกายแสง", en: "Incandescent Arcana" },
  S12: { th: "ปฐมบทแห่งยุคใหม่", en: "Paradigm Trigger" },
  S12a: { th: "จักรวาลแห่ง VSTAR", en: "VSTAR Universe" },
  SCD: { th: "V Starter Deck เกรทพาวเวอร์", en: "V Starter Deck Great Power" },
  SV1S: { th: "สการ์เล็ต ex", en: "Scarlet ex" },
  SV1V: { th: "ไวโอเล็ต ex", en: "Violet ex" },
  SV1a: { th: "ทริปเปิลบีต", en: "Triplet Beat" },
  SV2D: { th: "เคลย์เบิสต์", en: "Clay Burst" },
  SV2P: { th: "สโนว์ฮาซาร์ด", en: "Snow Hazard" },
  SV2a: { th: "โปเกมอนการ์ด 151", en: "Pokémon Card 151" },
  SV3: { th: "ราชาแห่งเพลิงกาฬ", en: "Ruler of the Black Flame" },
  SV3a: { th: "คลื่นพิโรธ", en: "Raging Surf" },
  SV4K: { th: "เสียงคำรามจากอดีต", en: "Ancient Roar" },
  SV4M: { th: "ประกายแสงจากอนาคต", en: "Future Flash" },
  SV4a: { th: "ไชนีเทรเชอร์ ex", en: "Shiny Treasure ex" },
  SV5K: { th: "อำนาจอนารยะ", en: "Wild Force" },
  SV5M: { th: "ตุลาการไซเบอร์", en: "Cyber Judge" },
  SV5a: { th: "หมอกสีชาด", en: "Crimson Haze" },
  SV6: { th: "หน้ากากจอมลวงตา", en: "Transformation Mask" },
  SV7s: { th: "แสงนำทางแห่งสเตลลาร์", en: "Stellar Guidance" },
  SV8a: { th: "เทศกาลเทรัสตัล ex", en: "Terastal Fest ex" },
  SV8s: { th: "สเตลลาร์สายฟ้าฟาด", en: "Stellar Lightning" },
  SV9s: { th: "สายใยแห่งโชคชะตา", en: "Bonds of Destiny" },
  SV10s: { th: "การผงาดของผู้ไร้พ่าย", en: "Rise of the Invincible" },
  SV11s: { th: "แบล็ก & ไวท์", en: "Black & White" },
  SVDs: { th: "ex คอมแพกต์เด็ค", en: "ex Compact Deck" },
  SVK: { th: "เด็คบิลด์บ็อกซ์ สเตลลาร์มิราเคิล", en: "Stellar Miracle Deck Build Box" },
  SVM: { th: "Starter Deck ดับเบิล ex Generations!", en: "Starter Deck Double ex Generations" },
  SVTL: { th: "แท็กติกเด็ค ลิซาร์ดอน ex เทรัสตัล", en: "Tactics Deck Charizard ex Terastal" },
};

/** Full English set name for Japanese cards (always English, even when UI is Thai). */
export function formatJpSetName(setCode: string, includeCode = true): string {
  const full = JP_SET_NAMES_EN[setCode] || JP_SET_NAMES_EN[setCode.toUpperCase()];
  if (!full) return setCode;
  return includeCode ? `${full} (${setCode})` : full;
}

/** Full set name for Thai cards (Thai name in Thai UI, English name in English UI). */
export function formatThaiSetName(
  setCode: string,
  lang: UiLang,
  fallbackSetNameTh?: string,
  includeCode = true
): string {
  const entry = THAI_SET_NAMES[setCode];
  const full =
    lang === "th"
      ? entry?.th || fallbackSetNameTh || setCode
      : entry?.en || fallbackSetNameTh || setCode;
  if (full === setCode) return setCode;
  return includeCode ? `${full} (${setCode})` : full;
}


/** Official Pokémon TCG printed 3-letter set codes for modern English expansions */
export const EN_OFFICIAL_SET_CODES: Record<string, string> = {
  "151": "MEW",
  "Scarlet & Violet": "SVI",
  "Paldea Evolved": "PAL",
  "Obsidian Flames": "OBF",
  "Paradox Rift": "PAR",
  "Paldean Fates": "PAF",
  "Temporal Forces": "TEF",
  "Twilight Masquerade": "TWM",
  "Shrouded Fable": "SFA",
  "Stellar Crown": "SCR",
  "Scarlet & Violet Black Star Promos": "SVP",
  "Sword & Shield": "SSH",
  "Rebel Clash": "RCL",
  "Darkness Ablaze": "DAA",
  "Champion's Path": "CPA",
  "Vivid Voltage": "VIV",
  "Shining Fates": "SHF",
  "Shining Fates Shiny Vault": "SHF-SV",
  "Battle Styles": "BST",
  "Chilling Reign": "CRE",
  "Evolving Skies": "EVS",
  "Celebrations": "CEL",
  "Fusion Strike": "FST",
  "Brilliant Stars": "BRS",
  "Brilliant Stars Trainer Gallery": "BRS-TG",
  "Astral Radiance": "ASR",
  "Astral Radiance Trainer Gallery": "ASR-TG",
  "Pokémon GO": "PGO",
  "Lost Origin": "LOR",
  "Lost Origin Trainer Gallery": "LOR-TG",
  "Silver Tempest": "SIT",
  "Silver Tempest Trainer Gallery": "SIT-TG",
  "Crown Zenith": "CRZ",
  "Crown Zenith Galarian Gallery": "CRZ-GG",
  "SWSH Black Star Promos": "SWSHP",
  "Sun & Moon": "SUM",
  "Guardians Rising": "GRI",
  "Burning Shadows": "BUS",
  "Shining Legends": "SLG",
  "Crimson Invasion": "CIN",
  "Ultra Prism": "UPR",
  "Forbidden Light": "FLI",
  "Celestial Storm": "CES",
  "Dragon Majesty": "DRM",
  "Lost Thunder": "LOT",
  "Team Up": "TEU",
  "Detective Pikachu": "DET",
  "Unbroken Bonds": "UNB",
  "Unified Minds": "UNM",
  "Hidden Fates": "HIF",
  "Cosmic Eclipse": "CEC",
  "SM Black Star Promos": "SMP",
  "Evolutions": "EVO",
  "Generations": "GEN",
  "Flashfire": "FLF",
  "Phantom Forces": "PHF",
  "Roaring Skies": "ROS",
  "Ancient Origins": "AOR",
  "BREAKthrough": "BKT",
  "BREAKpoint": "BKP",
  "Fates Collide": "FCO",
  "Steam Siege": "STS",
  "Base": "BS",
  "Base Set 2": "B2",
  "Jungle": "JU",
  "Fossil": "FO",
  "Team Rocket": "TR",
};

/** Full English set name with official set code in parentheses, e.g. "151 (MEW)". */
export function formatEnSetName(
  collection: string,
  fallbackCode?: string
): string {
  const code = EN_OFFICIAL_SET_CODES[collection] || fallbackCode;
  if (!code) return collection;
  return `${collection} (${code})`;
}
