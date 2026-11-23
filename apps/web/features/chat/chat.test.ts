import { describe, expect, it } from "vitest";
import { SseParser } from "./sse";
import { parseSnippet } from "./snippet";
import { splitBlocks } from "./blocks";

describe("SseParser", () => {
  it("parses events split across chunks and ignores comments", () => {
    const p = new SseParser();
    expect(p.feed(": ping\n\nevent: token\nda")).toEqual([]);
    const out = p.feed('ta: {"delta":"a"}\n\nevent: done\ndata: {}\n\n');
    expect(out.map((e) => e.event)).toEqual(["token", "done"]);
    expect(JSON.parse(out[0]!.data)).toEqual({ delta: "a" });
  });
  it("handles CRLF", () => {
    const out = new SseParser().feed("id: 3\r\nevent: x\r\ndata: 1\r\n\r\n");
    expect(out).toEqual([{ id: "3", event: "x", data: "1" }]);
  });
});

describe("parseSnippet", () => {
  it("only honours <mark> and treats other markup as text", () => {
    const parts = parseSnippet("a &lt;b&gt; <mark>hit</mark> <img src=x>");
    expect(parts[0]).toEqual({ text: "a <b> ", mark: false });
    expect(parts[1]).toEqual({ text: "hit", mark: true });
    expect(parts[2]?.text).toBe(" <img src=x>");
  });
});

describe("splitBlocks", () => {
  it("extracts fenced code, including unterminated", () => {
    const b = splitBlocks("hi\n```ts\nlet a=1\n```\nbye\n```\nopen");
    expect(b.map((x) => x.kind)).toEqual(["text", "code", "text", "code"]);
    expect(b[1]).toMatchObject({ lang: "ts", text: "let a=1" });
  });
});
