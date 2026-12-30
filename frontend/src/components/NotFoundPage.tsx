import { Link } from "react-router";

export function NotFoundPage() {
  return (
    <>
      <h1>Page not found</h1>
      <p>
        This page does not exist. Go to <Link to="/health">System health</Link>.
      </p>
    </>
  );
}
