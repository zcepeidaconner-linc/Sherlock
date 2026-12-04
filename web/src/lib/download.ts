// Hands a file the app holds to the browser to save, as if it had been
// downloaded: an object URL on a link with the download attribute, clicked
// once, then let go.
export function saveFile(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  // After the click has handed the file over; Safari needs the moment.
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
