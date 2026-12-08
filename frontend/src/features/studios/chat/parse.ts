/**
 * 말로 편집: 한 줄 → 할 일(색 · 회전 · 줌 · 장면 길이). 규칙만 쓰고 밖으로 보내지 않는다.
 * 빠진 값(어느 물체 · 어느 장면 · 무슨 색)은 여기서 짐작하지 않고 null 로 두어, 화면이 골라 달라고 묻는다.
 * 낱말은 한국어 · 영어 · 중국어 · 일본어. 비교는 소문자 · NFKC 로.
 */
export type ChatKind = "color" | "spin" | "zoom" | "time";

export interface ChatIntent {
  kind: ChatKind;
  objectId: string | null;
  segment: number | null;
  color: string | null;
  /** 줌: 몇 배 가까이 · 시간: 몇 배 길게 · 회전: 몇 배 빠르게(지금 값에 곱함). */
  factor: number | null;
  /** 시간: 장면 길이(초) · 회전: 한 바퀴 걸리는 초. */
  seconds: number | null;
  /** 회전: 초당 각도. */
  degPerSecond: number | null;
  stop: boolean;
}

export interface Parsed {
  intents: ChatIntent[];
  help: boolean;
}

export interface ParseContext {
  objects: { id: string; name: string }[];
  segmentCount: number;
}

const COLOR_WORDS = ["색", "칠", "color", "colour", "颜色", "顏色", "色"];
const SPIN_WORDS = ["회전", "돌려", "돌리", "돌아", "빙글", "스핀", "rotat", "spin", "turn", "旋转", "转动", "回転", "回し"];
const ZOOM_WORDS = ["줌", "확대", "축소", "가까이", "멀리", "다가", "클로즈", "zoom", "closer", "close-up", "farther", "放大", "缩小", "拉近", "拉远", "ズーム", "寄せ", "引き"];
const TIME_WORDS = ["길이", "시간", "길게", "짧게", "늘려", "줄여", "duration", "longer", "shorter", "length", "时长", "时间", "時間", "長さ", "長く", "短く"];
const HELP_WORDS = ["도움", "뭘 할 수", "뭐 할 수", "help", "what can", "帮助", "ヘルプ"];
const MORE = ["빠르게", "빨리", "세게", "강하게", "가까이", "확대", "길게", "늘려", "더 크게", "faster", "stronger", "closer", "zoom in", "longer", "more", "快", "放大", "拉近", "强", "速く", "強く", "寄せ", "長く"];
const LESS = ["느리게", "천천히", "약하게", "살짝", "멀리", "축소", "짧게", "줄여", "slower", "weaker", "farther", "zoom out", "shorter", "less", "慢", "缩小", "拉远", "弱", "遅く", "ゆっくり", "引き", "短く"];
const STOP = ["멈춰", "멈추", "정지", "그만", "없애", "꺼", "끄", "stop", "remove", "停止", "停下", "止め"];
const STEP = 1.5;

/** 색 이름 → 값. 긴 낱말부터 찾는다(예: "남색"이 "색"보다 먼저). */
export const NAMED_COLORS: { words: string[]; hex: string }[] = [
  { words: ["빨강", "빨간", "붉은", "red", "红", "赤"], hex: "#e53935" },
  { words: ["주황", "orange", "橙", "オレンジ"], hex: "#fb8c00" },
  { words: ["노랑", "노란", "yellow", "黄"], hex: "#fdd835" },
  { words: ["초록", "녹색", "green", "绿", "緑"], hex: "#43a047" },
  { words: ["하늘", "sky", "天蓝", "水色"], hex: "#4fc3f7" },
  { words: ["파랑", "파란", "blue", "蓝", "青"], hex: "#1e88e5" },
  { words: ["남색", "navy", "藏青", "紺"], hex: "#1a237e" },
  { words: ["보라", "purple", "violet", "紫"], hex: "#8e24aa" },
  { words: ["분홍", "핑크", "pink", "粉", "ピンク"], hex: "#ec407a" },
  { words: ["흰", "하얀", "흰색", "white", "白"], hex: "#ffffff" },
  { words: ["검정", "검은", "black", "黑", "黒"], hex: "#111111" },
  { words: ["회색", "gray", "grey", "灰"], hex: "#9e9e9e" },
  { words: ["금색", "gold", "金色"], hex: "#d4af37" },
  { words: ["은색", "silver", "银", "銀"], hex: "#c0c0c0" },
];

const ORDINALS: [string[], number][] = [
  [["첫", "first", "第一", "1番目"], 0],
  [["두 번째", "두번째", "second", "第二", "2番目"], 1],
  [["세 번째", "세번째", "third", "第三", "3番目"], 2],
  [["네 번째", "네번째", "fourth", "第四", "4番目"], 3],
  [["다섯 번째", "다섯번째", "fifth", "第五", "5番目"], 4],
];
const LAST = ["마지막", "last", "最后", "最後"];
const SEGMENT_NUMBER = /(\d+)\s*(?:번째|번|st|nd|rd|th|番目)?\s*(?:장면|씬|컷|shot|scene|cut|镜头|场景|シーン|カット)|(?:장면|씬|컷|shot|scene|cut|镜头|场景|シーン|カット)\s*#?\s*(\d+)(?!\d|\.\d|\s*(?:배|x|×|倍|초|秒|s(?![a-z])|sec|%|도|°|deg))|第\s*(\d+)\s*(?:个)?\s*(?:镜头|场景)/;
const SECONDS = /(\d+(?:\.\d+)?)\s*(?:초|seconds?|secs?|s(?![a-z])|秒)/;
const PER_SECOND = /(?:초당|per second|每秒|毎秒)\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*(?:도|°|deg(?:rees)?|度)\s*(?:\/\s*s|per second|毎秒)?/;
const TIMES = /(\d+(?:\.\d+)?)\s*(?:배|x|×|倍)/;
const PERCENT = /(\d+(?:\.\d+)?)\s*%/;
const HEX = /#[0-9a-f]{6}\b/;

const has = (text: string, words: string[]) => words.some((w) => text.includes(w));

function segmentOf(text: string, count: number): { index: number | null; rest: string } {
  const m = text.match(SEGMENT_NUMBER);
  if (m) {
    const n = Number(m[1] ?? m[2] ?? m[3]);
    return { index: n >= 1 && n <= count ? n - 1 : null, rest: text.replace(m[0], " ") };
  }
  if (has(text, LAST) && count > 0) return { index: count - 1, rest: text };
  for (const [words, index] of ORDINALS) if (has(text, words) && index < count) return { index, rest: text };
  return { index: null, rest: text };
}

/** 이름이 글에 그대로 있거나, 왼손 · 오른손 같은 말이 이름의 left · right 와 맞으면 그 물체. 여럿이면 짐작하지 않는다. */
function objectOf(text: string, objects: ParseContext["objects"]): string | null {
  const named = objects.filter((o) => o.name.trim() && text.includes(o.name.trim().toLowerCase()));
  if (named.length === 1) return named[0].id;
  const side = has(text, ["왼손", "왼쪽", "left", "左"]) ? "left" : has(text, ["오른손", "오른쪽", "right", "右"]) ? "right" : null;
  if (side) {
    const sided = objects.filter((o) => o.name.toLowerCase().includes(side));
    if (sided.length === 1) return sided[0].id;
  }
  return null;
}

function colorOf(text: string): string | null {
  const hex = text.match(HEX);
  if (hex) return hex[0];
  const found = NAMED_COLORS.flatMap((c) => c.words.map((w) => ({ w, hex: c.hex }))).filter((c) => text.includes(c.w));
  found.sort((a, b) => b.w.length - a.w.length);
  return found[0]?.hex ?? null;
}

function factorOf(text: string): number | null {
  const times = text.match(TIMES);
  const less = has(text, LESS);
  if (times) {
    const v = Number(times[1]);
    return v > 0 ? (less && v > 1 ? 1 / v : v) : null;
  }
  const percent = text.match(PERCENT);
  if (percent) {
    const p = Number(percent[1]) / 100;
    return less ? Math.max(0.1, 1 - p) : 1 + p;
  }
  if (has(text, LESS)) return 1 / STEP;
  if (has(text, MORE)) return STEP;
  return null;
}

export function parseCommand(input: string, ctx: ParseContext): Parsed {
  const text = input.normalize("NFKC").toLowerCase();
  const { index: segment, rest } = segmentOf(text, ctx.segmentCount);
  const objectId = objectOf(text, ctx.objects);
  const perSecond = rest.match(PER_SECOND);
  const restNoRate = perSecond ? rest.replace(perSecond[0], " ") : rest;
  const seconds = restNoRate.match(SECONDS);
  const kinds: ChatKind[] = [];
  if (has(text, COLOR_WORDS) || (colorOf(text) && !has(text, SPIN_WORDS) && !has(text, ZOOM_WORDS))) kinds.push("color");
  if (has(text, SPIN_WORDS)) kinds.push("spin");
  if (has(text, ZOOM_WORDS)) kinds.push("zoom");
  // 회전 문장의 "4초"·"시간"은 한 바퀴 시간이다. 회전과 함께면 "길이"라고 해야 장면 길이로 본다.
  const spinning = kinds.includes("spin");
  if (spinning ? has(text, ["길이", "duration", "length", "时长", "長さ"]) : has(text, TIME_WORDS) || seconds) kinds.push("time");
  const factor = factorOf(restNoRate);
  const intents = kinds.map<ChatIntent>((kind) => ({
    kind,
    objectId: kind === "color" || kind === "spin" ? objectId : null,
    segment: kind === "zoom" || kind === "time" || kind === "spin" ? segment : null,
    color: kind === "color" ? colorOf(text) : null,
    factor: kind === "color" ? null : kind === "time" && seconds ? null : factor,
    seconds: kind === "time" || kind === "spin" ? (seconds ? Number(seconds[1]) : null) : null,
    degPerSecond: kind === "spin" && perSecond ? Number(perSecond[1] ?? perSecond[2]) : null,
    stop: kind === "spin" && has(text, STOP),
  }));
  return { intents, help: has(text, HELP_WORDS) };
}
