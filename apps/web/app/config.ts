/**
 * Where the Python analyzer runs. Set NEXT_PUBLIC_API_URL when deploying
 * (for example in Vercel's project settings); it is baked in at build time.
 */
export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");
