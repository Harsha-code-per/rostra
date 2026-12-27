import type { NextConfig } from "next";

// Optional second address for the platform console, e.g. https://admin.example.com. Without it the console stays at /platform-admin.
const ADMIN_URL = process.env.NEXT_PUBLIC_ADMIN_URL?.replace(/\/$/, "");
const SITE_URL = process.env.NEXT_PUBLIC_SITE_URL?.replace(/\/$/, "");
if (ADMIN_URL && !SITE_URL) throw new Error("NEXT_PUBLIC_ADMIN_URL also needs NEXT_PUBLIC_SITE_URL");
const adminHost = ADMIN_URL ? [{ type: "host" as const, value: new URL(ADMIN_URL).hostname.replaceAll(".", "\\.") }] : [];

const nextConfig: NextConfig = {
  poweredByHeader: false,
  redirects: async () =>
    ADMIN_URL
      ? [
          { source: "/", has: adminHost, destination: "/platform-admin", permanent: false },
          // Customer pages are not served from the console's address, and the console is not served from theirs.
          { source: "/:path((?!platform-admin|forgot-password|_next/|.*\\.).+)", has: adminHost, destination: `${SITE_URL}/:path`, permanent: false },
          { source: "/platform-admin/:path*", missing: adminHost, destination: `${ADMIN_URL}/platform-admin/:path*`, permanent: false },
        ]
      : [],
  headers: async () => [
    {
      source: "/:path*",
      headers: [
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
        { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
      ],
    },
    { source: "/platform-admin/:path*", headers: [{ key: "X-Robots-Tag", value: "noindex, nofollow" }] },
    {
      // The folder name carries the version, so these files never change and repeat visits download nothing.
      source: "/film/:path*",
      headers: [{ key: "Cache-Control", value: "public, max-age=31536000, immutable" }],
    },
  ],
};

export default nextConfig;
