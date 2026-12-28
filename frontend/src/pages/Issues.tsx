/** The issue list, pulled from the REST API. */

import type { Issue, Me } from "../app/api";
import { useIssuesQuery } from "../app/api";

const STATUS_STYLES: Record<string, string> = {
  triage: "bg-amber-100 text-amber-800",
  backlog: "bg-gray-100 text-gray-700",
  todo: "bg-blue-100 text-blue-800",
  in_progress: "bg-indigo-100 text-indigo-800",
  in_review: "bg-purple-100 text-purple-800",
  done: "bg-green-100 text-green-800",
  cancelled: "bg-gray-100 text-gray-500",
};

function StatusPill({ status }: { status: string }) {
  const style = STATUS_STYLES[status] ?? "bg-gray-100 text-gray-700";
  return (
    <span className={`px-2 py-0.5 rounded text-xs ${style}`}>
      {status.replace("_", " ")}
    </span>
  );
}

function Row({ issue }: { issue: Issue }) {
  return (
    <li className="flex items-center gap-4 px-4 py-3 border-b border-gray-100 hover:bg-gray-50">
      <span className="font-mono text-xs text-gray-500 w-20 shrink-0">
        {issue.identifier}
      </span>
      <span className="flex-1 text-sm text-gray-900 truncate">
        {issue.title}
      </span>
      {issue.is_incident && (
        <span className="px-2 py-0.5 rounded text-xs bg-red-100 text-red-800">
          {issue.severity}
        </span>
      )}
      <StatusPill status={issue.status} />
      <span className="text-xs text-gray-500 w-32 shrink-0 text-right truncate">
        {issue.assignee ? issue.assignee.name : "Unassigned"}
      </span>
    </li>
  );
}

export default function Issues({ me }: { me: Me }) {
  const { data, isLoading, error } = useIssuesQuery();

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white border-b border-gray-200 px-6 py-4 flex items-center justify-between">
        <h1 className="text-lg font-medium text-gray-900">IMG Desk</h1>
        <span className="text-sm text-gray-500">{me.email}</span>
      </header>

      <main className="max-w-4xl mx-auto px-6 py-8">
        <h2 className="text-sm font-medium text-gray-700 mb-3">
          Issues {data ? `(${data.count})` : ""}
        </h2>

        <div className="bg-white border border-gray-200 rounded-lg overflow-hidden">
          {isLoading && (
            <p className="px-4 py-6 text-sm text-gray-500">Loading...</p>
          )}
          {error && (
            <p className="px-4 py-6 text-sm text-red-600">
              Could not load issues.
            </p>
          )}
          {data && data.results.length === 0 && (
            <p className="px-4 py-6 text-sm text-gray-500">
              Nothing here yet.
            </p>
          )}
          <ul>
            {data?.results.map((issue) => (
              <Row key={issue.id} issue={issue} />
            ))}
          </ul>
        </div>
      </main>
    </div>
  );
}
