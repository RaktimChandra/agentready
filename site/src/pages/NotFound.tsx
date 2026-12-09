import { Link } from 'react-router-dom';

export function NotFound() {
  return (
    <div className="wrap section section--flush prose">
      <span className="kicker">Not found</span>
      <h1>There is no page here.</h1>
      <p>
        The address may be from an older version of the site.{' '}
        <Link to="/">Start from the overview</Link>.
      </p>
    </div>
  );
}
