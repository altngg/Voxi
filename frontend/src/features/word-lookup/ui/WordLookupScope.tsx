import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { DICTIONARY_LANGUAGE_ID } from "../../../shared/api/dictionary";
import {
  getScopedSelection,
  isSameRange,
  readSelectedWord,
  type SelectedWord,
} from "../lib/selected-word";
import { WordLookupPopover } from "./WordLookupPopover";

type Props = {
  languageId: number;
  children: ReactNode;
};

export const WordLookupScope = ({ languageId, children }: Props) => {
  const scopeRef = useRef<HTMLDivElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);
  const suppressClick = useRef(false);
  const previousFocus = useRef<HTMLElement | null>(null);
  const [selection, setSelection] = useState<SelectedWord | null>(null);
  const enabled = languageId === DICTIONARY_LANGUAGE_ID;

  const close = useCallback(() => {
    if (popoverRef.current?.contains(document.activeElement)) {
      previousFocus.current?.focus({ preventScroll: true });
    }
    previousFocus.current = null;
    setSelection(null);
  }, []);

  useEffect(() => {
    const scope = scopeRef.current;
    if (!scope || !enabled) return;

    let timer: number | undefined;
    let gesture: {
      pointerId: number;
      x: number;
      y: number;
      before: Range | null;
    } | null = null;

    const queueLookup = (delay: number) => {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        if (!getScopedSelection(scope)) return;
        const next = readSelectedWord(scope);
        setSelection((current) =>
          current && next && isSameRange(current.range, next.range)
            ? current
            : next,
        );
      }, delay);
    };

    const onPointerDown = (event: PointerEvent) => {
      if (!event.isPrimary || event.button !== 0) return;
      window.clearTimeout(timer);
      suppressClick.current = false;
      gesture = null;

      const target = event.target;
      if (!(target instanceof Node) || popoverRef.current?.contains(target)) {
        return;
      }

      previousFocus.current = null;
      setSelection(null);
      if (scope.contains(target)) {
        gesture = {
          pointerId: event.pointerId,
          x: event.clientX,
          y: event.clientY,
          before: getScopedSelection(scope)?.cloneRange() ?? null,
        };
      }
    };

    const onPointerUp = (event: PointerEvent) => {
      if (gesture?.pointerId !== event.pointerId) return;
      const after = getScopedSelection(scope);
      const dragged =
        Math.hypot(event.clientX - gesture.x, event.clientY - gesture.y) >= 4;
      if (after && (dragged || !isSameRange(gesture.before, after))) {
        // A text drag on a label/button must not change the answer.
        suppressClick.current = true;
        queueLookup(0);
      }
      gesture = null;
    };

    const onPointerCancel = (event: PointerEvent) => {
      if (gesture?.pointerId !== event.pointerId) return;
      gesture = null;
      queueLookup(250);
    };

    const onSelectionChange = () => {
      if (!gesture) queueLookup(250);
    };

    const onKeyDown = (event: KeyboardEvent) => {
      const popover = popoverRef.current;
      if (!popover || event.defaultPrevented) return;

      if (event.key === "Escape") {
        event.preventDefault();
        window.clearTimeout(timer);
        close();
      } else if (
        event.key === "Tab" &&
        !event.shiftKey &&
        !previousFocus.current &&
        !popover.contains(document.activeElement)
      ) {
        event.preventDefault();
        if (document.activeElement instanceof HTMLElement) {
          previousFocus.current = document.activeElement;
        }
        popover.querySelector("button")?.focus({ preventScroll: true });
      }
    };

    document.addEventListener("pointerdown", onPointerDown, true);
    document.addEventListener("pointerup", onPointerUp, true);
    document.addEventListener("pointercancel", onPointerCancel, true);
    document.addEventListener("selectionchange", onSelectionChange);
    document.addEventListener("keydown", onKeyDown);

    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("pointerdown", onPointerDown, true);
      document.removeEventListener("pointerup", onPointerUp, true);
      document.removeEventListener("pointercancel", onPointerCancel, true);
      document.removeEventListener("selectionchange", onSelectionChange);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [enabled, close]);

  return (
    <div
      ref={scopeRef}
      onClickCapture={(event) => {
        if (suppressClick.current && event.detail > 0) {
          event.preventDefault();
          event.stopPropagation();
        }
      }}
    >
      {children}
      {enabled && selection ? (
        <WordLookupPopover
          key={selection.word}
          selection={selection}
          popoverRef={popoverRef}
          onClose={close}
        />
      ) : null}
    </div>
  );
};
