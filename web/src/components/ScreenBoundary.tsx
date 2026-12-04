// One broken screen shows a plain message with the error ID instead of blanking
// the whole app. The ID is what Sentry files the error under.
import { Component, type ErrorInfo, type ReactNode } from "react";

import { reportError } from "../lib/monitoring";

type State = { failed: boolean; errorId: string };

export default class ScreenBoundary extends Component<{ children: ReactNode }, State> {
  override state: State = { failed: false, errorId: "" };

  static getDerivedStateFromError(): Partial<State> {
    return { failed: true };
  }

  override componentDidCatch(error: Error, info: ErrorInfo): void {
    this.setState({ errorId: reportError(Object.assign(error, { componentStack: info.componentStack })) });
  }

  override render(): ReactNode {
    if (!this.state.failed) return this.props.children;
    return (
      <section role="alert" style={{ padding: "var(--space-6)" }}>
        <h2>This screen hit a problem.</h2>
        <p>It has been reported.{this.state.errorId ? ` Error ID: ${this.state.errorId}` : ""}</p>
        <button type="button" onClick={() => window.location.reload()}>Reload</button>
      </section>
    );
  }
}
