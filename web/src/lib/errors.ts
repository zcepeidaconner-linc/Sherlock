// What a person reads when something fails (spec section 4): never a stack
// trace, SQL, or a server's internals.
//   - The API's expected refusals and 4xx messages are already written for people.
//   - An unexpected API error carries an error ID the server reported it under.
//   - A database refusal becomes a plain sentence.
//   - Anything else goes to Sentry, and the message carries its error ID.
import { ApiError, UNREACHABLE } from "./api";
import { reportError } from "./monitoring";

type PostgrestLike = { code: string; message: string; details?: string | null };

// How browsers word a request that never reached the server: Chrome, Firefox,
// Safari, and React Native's fetch. supabase-js passes the same words on.
const NETWORK_FAILURE = /failed to fetch|networkerror|load failed|network request failed/i;

function isPostgrestError(error: unknown): error is PostgrestLike {
  return typeof error === "object" && error !== null
    && typeof (error as PostgrestLike).code === "string"
    && typeof (error as PostgrestLike).message === "string";
}

export function somethingWentWrong(errorId: string): string {
  return errorId ? `Something went wrong. Error ID: ${errorId}` : "Something went wrong.";
}

// "notes_title_check" -> "title": the column a check constraint is named for.
function checkedField(message: string): string | null {
  const name = /check constraint "([^"]+)"/.exec(message)?.[1];
  if (!name) return null;
  const parts = name.replace(/_check$/, "").split("_");
  return parts.length > 1 ? parts.slice(1).join(" ") : parts[0] ?? null;
}

export function friendlyError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.errorId) return somethingWentWrong(error.errorId);
    if (error.status === 0 || error.status < 500) return error.message;
    return somethingWentWrong(reportError(error));
  }
  if (isPostgrestError(error)) {
    switch (error.code) {
      case "42501":
        return "You don't have access to that.";
      case "23505":
        return "That already exists.";
      case "23502":
        return "Fill in every required field.";
      case "23514": {
        const field = checkedField(error.message);
        return field ? `That ${field} is not allowed. Check it and try again.` : "That value is not allowed.";
      }
      case "PGRST301":
      case "PGRST303":
        return "Your session has expired. Sign in again.";
      case "":
        if (NETWORK_FAILURE.test(error.message)) return UNREACHABLE;
    }
  }
  if (error instanceof TypeError && NETWORK_FAILURE.test(error.message)) return UNREACHABLE;
  return somethingWentWrong(reportError(error));
}
