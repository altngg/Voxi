export const LOOKUP_TEXT_SELECTOR = "[data-word-lookup-text]";

export type SelectedWord = {
  word: string;
  range: Range;
};

const WORD_TOKEN = /[\p{L}\p{M}\p{N}]+(?:['’‑-][\p{L}\p{M}\p{N}]+)*/gu;
const LOOKUP_WORD = /^[a-zA-Z]+$/;

export const getScopedSelection = (scope: HTMLElement): Range | null => {
  const selection = window.getSelection();
  if (!selection || selection.rangeCount !== 1 || selection.isCollapsed) {
    return null;
  }
  const range = selection.getRangeAt(0);
  return scope.contains(range.commonAncestorContainer) ? range : null;
};

export const readSelectedWord = (scope: HTMLElement): SelectedWord | null => {
  const selection = getScopedSelection(scope);
  if (!selection) {
    return null;
  }

  const ancestor = selection.commonAncestorContainer;
  const source = (
    ancestor instanceof Element ? ancestor : ancestor.parentElement
  )?.closest(LOOKUP_TEXT_SELECTOR);
  if (!source || !scope.contains(source) || !(source.firstChild instanceof Text)) {
    return null;
  }
  const text = source.firstChild;

  const before = document.createRange();
  before.setStart(text, 0);
  before.setEnd(selection.startContainer, selection.startOffset);
  const start = before.toString().length;
  const end = start + selection.toString().length;
  const selectedTokens = [...text.data.matchAll(WORD_TOKEN)].filter(
    (token) => token.index < end && token.index + token[0].length > start,
  );
  const token = selectedTokens[0];
  if (selectedTokens.length !== 1 || !token || !LOOKUP_WORD.test(token[0])) {
    return null;
  }

  const range = document.createRange();
  range.setStart(text, token.index);
  range.setEnd(text, token.index + token[0].length);
  return { word: token[0].toLowerCase(), range };
};

export const isSameRange = (first: Range | null, second: Range | null) =>
  first?.startContainer === second?.startContainer &&
  first?.startOffset === second?.startOffset &&
  first?.endContainer === second?.endContainer &&
  first?.endOffset === second?.endOffset;
