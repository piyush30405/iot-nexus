/** Reads a text field from submitted form data (file inputs and missing fields read as ""). */
export function formValue(data: FormData, name: string): string {
  const value = data.get(name);
  return typeof value === "string" ? value : "";
}
