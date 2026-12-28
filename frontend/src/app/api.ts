/** Every call to the backend goes through here. */

import { createApi, fetchBaseQuery } from "@reduxjs/toolkit/query/react";

export type Person = {
  id: number;
  email: string;
  name: string;
};

export type Issue = {
  id: number;
  identifier: string;
  app: string;
  title: string;
  type: string;
  status: string;
  priority: string;
  assignee: Person | null;
  reporter: Person | null;
  is_incident: boolean;
  severity: string | null;
  created_at: string;
};

export type Me = {
  email: string;
  name: string;
  roles: Record<string, string>;
  stats: {
    issues_raised: number;
    issues_resolved: number;
    workbooks_written: number;
    average_hours_to_resolve: number | null;
  };
};

type Page<T> = { count: number; results: T[] };

export const api = createApi({
  reducerPath: "api",
  baseQuery: fetchBaseQuery({ baseUrl: "/api/", credentials: "include" }),
  tagTypes: ["Me", "Issue"],
  endpoints: (build) => ({
    me: build.query<Me, void>({
      query: () => "me/",
      providesTags: ["Me"],
    }),
    login: build.mutation<{ detail: string }, { email: string; password: string }>({
      query: (body) => ({ url: "auth/login/", method: "POST", body }),
      invalidatesTags: ["Me", "Issue"],
    }),
    issues: build.query<Page<Issue>, void>({
      query: () => "issues/",
      providesTags: ["Issue"],
    }),
  }),
});

export const { useMeQuery, useLoginMutation, useIssuesQuery } = api;
