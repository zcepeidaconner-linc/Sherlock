import { Link } from "react-router";

export default function NotFound() {
  return (
    <section>
      <h2>There is nothing here.</h2>
      <p><Link to="/">Go to the start</Link></p>
    </section>
  );
}
