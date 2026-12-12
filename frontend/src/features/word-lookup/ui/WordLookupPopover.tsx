import { useId, useLayoutEffect, useState, type FormEvent, type RefObject } from "react";
import { createPortal } from "react-dom";
import { useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import {
  lookupDictionaryWord,
  useCreateDictionaryEntryMutation,
} from "../../../shared/api/dictionary";
import { Button } from "../../../shared/ui/Button";
import { Input } from "../../../shared/ui/Input";
import { Textarea } from "../../../shared/ui/Textarea";
import type { SelectedWord } from "../lib/selected-word";

type Props = {
  selection: SelectedWord;
  popoverRef: RefObject<HTMLDivElement | null>;
  onClose: () => void;
};

export const WordLookupPopover = ({ selection, popoverRef, onClose }: Props) => {
  const { word, range } = selection;
  const titleId = useId();
  const [editing, setEditing] = useState(false);
  const [customTranslation, setCustomTranslation] = useState("");
  const [customDefinition, setCustomDefinition] = useState("");
  const lookup = useQuery({
    queryKey: ["dictionary", "lookup", word],
    queryFn: ({ signal }) => lookupDictionaryWord(word, signal),
    staleTime: 5 * 60 * 1000,
    retry: false,
  });
  const save = useCreateDictionaryEntryMutation();
  const entry = lookup.data;
  const translation = entry?.translation?.trim() || entry?.translations[0]?.trim();
  const definition = entry?.definition?.trim();
  const translations = entry?.translations.filter((item) => item.trim() !== translation) ?? [];
  const savedTranslation =
    (editing || !translation ? customTranslation.trim() : "") || translation;
  const savedDefinition =
    (editing || !definition ? customDefinition.trim() : "") || definition;

  useLayoutEffect(() => {
    const popover = popoverRef.current;
    if (!popover) return;

    const updatePosition = () => {
      const gap = 12;
      const anchor = range.getBoundingClientRect();
      const { offsetWidth: width, offsetHeight: height } = popover;
      const viewport = window.visualViewport;
      const left = viewport?.offsetLeft ?? 0;
      const top = viewport?.offsetTop ?? 0;
      const right = left + (viewport?.width ?? window.innerWidth);
      const bottom = top + (viewport?.height ?? window.innerHeight);
      const spaceBelow = bottom - anchor.bottom;
      const spaceAbove = anchor.top - top;
      const desiredTop =
        spaceBelow >= height + gap || spaceBelow >= spaceAbove
          ? anchor.bottom + gap
          : anchor.top - height - gap;

      popover.style.left = `${Math.max(left + gap, Math.min(anchor.left, right - width - gap))}px`;
      popover.style.top = `${Math.max(top + gap, Math.min(desiredTop, bottom - height - gap))}px`;
    };

    updatePosition();
    const observer = new ResizeObserver(updatePosition);
    observer.observe(popover);
    window.addEventListener("scroll", updatePosition, true);
    window.addEventListener("resize", updatePosition);
    window.visualViewport?.addEventListener("resize", updatePosition);
    window.visualViewport?.addEventListener("scroll", updatePosition);

    return () => {
      observer.disconnect();
      window.removeEventListener("scroll", updatePosition, true);
      window.removeEventListener("resize", updatePosition);
      window.visualViewport?.removeEventListener("resize", updatePosition);
      window.visualViewport?.removeEventListener("scroll", updatePosition);
    };
  }, [range, popoverRef]);

  const handleSave = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!entry || !savedTranslation || !savedDefinition || save.isPending || save.isSuccess) {
      return;
    }

    save.mutate({
      word: entry.lemma || word,
      translation: savedTranslation,
      definition: savedDefinition,
      languageId: entry.languageId,
    });
  };

  return createPortal(
    <div
      ref={popoverRef}
      role="dialog"
      aria-labelledby={titleId}
      className="ui-card fixed z-50 max-h-[calc(100dvh-1.5rem)] w-88 max-w-[calc(100vw-1.5rem)] overflow-auto p-4 text-left text-sm text-(--text-primary)"
    >
      <header className="mb-3 flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 id={titleId} className="ui-section-title wrap-anywhere">
            <span lang="en">{word}</span>
          </h2>
          {entry?.lemma && entry.lemma !== word ? (
            <p className="text-(--text-secondary)">
              Начальная форма: <strong lang="en">{entry.lemma}</strong>
            </p>
          ) : null}
        </div>
        <Button
          variant="ghost"
          className="size-8 shrink-0 justify-center gap-0 p-0"
          aria-label="Закрыть перевод"
          onClick={onClose}
        >
          <X className="size-4" aria-hidden />
        </Button>
      </header>

      {lookup.isPending ? (
        <p role="status" className="text-(--text-secondary)">Ищем слово…</p>
      ) : null}
      {lookup.isError ? (
        <div className="space-y-3">
          <p role="alert" className="text-(--danger)">Не удалось загрузить перевод.</p>
          <Button
            variant="ghost"
            buttonName="Повторить"
            isPending={lookup.isFetching}
            onClick={() => void lookup.refetch()}
          />
        </div>
      ) : null}
      {entry ? (
        <form className="space-y-3 wrap-anywhere" onSubmit={handleSave}>
          {!editing && translation ? (
            <div>
              <p className="font-semibold">Перевод</p>
              <p>{translation}</p>
              {translations.length ? (
                <p className="text-(--text-secondary)">
                  Другие варианты: {translations.join("; ")}
                </p>
              ) : null}
            </div>
          ) : (
            <Input
              inputType="text"
              inputName="translation"
              title={translation ? "Перевод" : "Перевод не найден"}
              placeholder={translation || "Введите свой перевод"}
              value={customTranslation}
              onChange={setCustomTranslation}
              disabled={save.isPending || save.isSuccess}
              required={!translation}
            />
          )}
          {!editing && definition ? (
            <div>
              <p className="font-semibold">Объяснение</p>
              <p lang="en">{definition}</p>
            </div>
          ) : (
            <Textarea
              name="definition"
              label={definition ? "Объяснение" : "Объяснение не найдено"}
              placeholder={definition || "Введите своё объяснение"}
              value={customDefinition}
              onChange={(event) => setCustomDefinition(event.target.value)}
              disabled={save.isPending || save.isSuccess}
              required={!definition}
              rows={4}
            />
          )}
          {save.isError ? (
            <p role="alert" className="text-(--danger)">
              Не удалось добавить слово. Попробуйте ещё раз.
            </p>
          ) : null}
          {save.isSuccess ? (
            <p role="status" className="font-semibold">Добавлено в словарь</p>
          ) : (
            <Button
              buttonType="submit"
              buttonName="Добавить в словарь"
              disabled={!savedTranslation || !savedDefinition}
              isPending={save.isPending}
              className="w-full justify-center gap-0"
            />
          )}
          {(translation || definition) && !save.isSuccess ? (
            <Button
              variant="ghost"
              buttonName={editing ? "Вернуть данные словаря" : "Указать свои варианты"}
              className="w-full justify-center gap-0"
              disabled={save.isPending}
              onClick={() => setEditing((current) => !current)}
            />
          ) : null}
        </form>
      ) : null}
    </div>,
    document.body,
  );
};
