import { describe, expect, it } from "vitest";
import { apiUrlFor } from "./client";

describe("서버 주소", () => {
  it("정해 둔 주소가 먼저", () => expect(apiUrlFor("http://example.test:9000/", "3000")).toBe("http://example.test:9000"));
  it("화면 포트 + 5000", () => {
    expect(apiUrlFor(undefined, "3000")).toBe("http://127.0.0.1:8000");
    expect(apiUrlFor(undefined, "3010")).toBe("http://127.0.0.1:8010");
  });
  it("그 밖은 8000", () => {
    expect(apiUrlFor(undefined, "")).toBe("http://127.0.0.1:8000");
    expect(apiUrlFor(undefined, null)).toBe("http://127.0.0.1:8000");
  });
});
