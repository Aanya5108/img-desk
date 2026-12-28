/** Sign in with an email address and password. */

import type { FormEvent } from "react";
import { useState } from "react";

import { useLoginMutation } from "../app/api";

export default function Login() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [login, { isLoading, error }] = useLoginMutation();

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    await login({ email, password });
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-50">
      <form
        onSubmit={onSubmit}
        className="w-full max-w-sm bg-white border border-gray-200 rounded-lg p-8"
      >
        <h1 className="text-xl font-medium text-gray-900">IMG Desk</h1>
        <p className="mt-1 text-sm text-gray-500">Sign in to continue.</p>

        <label className="block mt-6 text-sm text-gray-700">
          Email
          <input
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            className="mt-1 w-full border border-gray-300 rounded px-3 py-2 text-sm"
          />
        </label>

        <label className="block mt-4 text-sm text-gray-700">
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            className="mt-1 w-full border border-gray-300 rounded px-3 py-2 text-sm"
          />
        </label>

        {error && (
          <p className="mt-4 text-sm text-red-600">
            That email address and password do not match an account.
          </p>
        )}

        <button
          type="submit"
          disabled={isLoading}
          className="mt-6 w-full bg-gray-900 text-white rounded py-2 text-sm disabled:opacity-50"
        >
          {isLoading ? "Signing in..." : "Sign in"}
        </button>
      </form>
    </div>
  );
}
