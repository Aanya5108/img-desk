/** Shows the issue list when signed in, the login page otherwise. */

import { useMeQuery } from "./app/api";
import Issues from "./pages/Issues";
import Login from "./pages/Login";

export default function App() {
  const { data: me, isLoading } = useMeQuery();

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center text-sm text-gray-500">
        Loading...
      </div>
    );
  }

  return me ? <Issues me={me} /> : <Login />;
}
