/** Every test title starts with a stable ID such as "API-AUTH-001". */
export function caseId(title: string): string {
  const match = /^([A-Z]+-[A-Z]+-\d{3})\b/.exec(title);
  if (!match) throw new Error(`Test title needs a case ID: ${title}`);
  return match[1];
}
