import { DICTIONARY_LANGUAGE_ID } from "../../shared/api/dictionary";

export {
  DICTIONARY_LANGUAGE_ID,
  useCreateDictionaryEntryMutation,
  useDeleteDictionaryEntryMutation,
  useDictionaryEntriesQuery,
  useUpdateDictionaryEntryMutation,
} from "../../shared/api/dictionary";
export type { DictionaryEntry } from "../../shared/api/dictionary";

export const DICTIONARY_LANGUAGE_NAME = "Английский";
export const DICTIONARY_LANGUAGES = [
  { id: DICTIONARY_LANGUAGE_ID, name: DICTIONARY_LANGUAGE_NAME },
] as const;

export const dictionaryLanguageName = (languageId: number) =>
  DICTIONARY_LANGUAGES.find((language) => language.id === languageId)?.name ??
  `Язык #${languageId}`;
