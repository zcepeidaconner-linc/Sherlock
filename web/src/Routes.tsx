// The signed-in app's routes, loaded only once someone is signed in, so the
// router is not part of the sign-in screen's JavaScript. Each screen loads on
// demand.
import { lazy, useMemo } from "react";
import { createBrowserRouter, RouterProvider } from "react-router";

import Shell from "./components/Shell";
import { screenOrWait } from "./lib/staleChunk";

const NotesList = lazy(() => import("./screens/notes/NotesList").then(screenOrWait));
const NoteEditor = lazy(() => import("./screens/notes/NoteEditor").then(screenOrWait));
const NotFound = lazy(() => import("./screens/NotFound").then(screenOrWait));

export default function Routes({ email, onSignOut }: { email: string; onSignOut: () => Promise<boolean> }) {
  const router = useMemo(() => createBrowserRouter([
    {
      path: "/",
      element: <Shell email={email} onSignOut={onSignOut} />,
      children: [
        { index: true, element: <NotesList /> },
        { path: "notes/new", element: <NoteEditor /> },
        { path: "notes/:id", element: <NoteEditor /> },
        { path: "*", element: <NotFound /> },
      ],
    },
  ]), [email, onSignOut]);
  return <RouterProvider router={router} />;
}
