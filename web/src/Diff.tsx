/** Characters that hide or reorder text must not slip past the person who approves. */
export function visible(text: string) {
  return text.replace(
    /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u00ad\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff\u{e0000}-\u{e007f}]/gu,
    (c) => `[hidden character U+${c.codePointAt(0)!.toString(16).toUpperCase().padStart(4, "0")}]`,
  );
}

type Line = { kind: "file" | "hunk" | "added" | "removed" | "same"; text: string; at?: number };

/** Counts the lines of each hunk, so a removed line that starts with "--" is not taken for a header. */
function read(diff: string): Line[] {
  let [before, after, oldLeft, newLeft] = [0, 0, 0, 0];
  return diff.trimEnd().split("\n").map((text): Line => {
    if (oldLeft > 0 || newLeft > 0) {
      if (text.startsWith("+")) return newLeft--, { kind: "added", text, at: after++ };
      if (text.startsWith("-")) return oldLeft--, { kind: "removed", text, at: before++ };
      if (text.startsWith("\\")) return { kind: "hunk", text };
      oldLeft--;
      newLeft--;
      before++;
      return { kind: "same", text, at: after++ };
    }
    const hunk = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@/.exec(text);
    if (!hunk) return { kind: text.startsWith("\\") ? "hunk" : "file", text };
    [before, after] = [Number(hunk[1]), Number(hunk[3])];
    [oldLeft, newLeft] = [Number(hunk[2] ?? 1), Number(hunk[4] ?? 1)];
    return { kind: "hunk", text };
  });
}

export function Diff({ text }: { text: string }) {
  return (
    <pre className="diff" aria-label="The exact change" tabIndex={0}>
      {read(text).map((line, i) => (
        <span key={i} className={line.kind}>
          <i aria-hidden="true">{line.at}</i>
          {visible(line.text) || " "}
        </span>
      ))}
    </pre>
  );
}
