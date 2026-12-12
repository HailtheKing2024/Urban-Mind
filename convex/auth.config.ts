import type { AuthConfig } from "convex/server";

const applicationID = process.env.GOOGLE_CLIENT_ID;

if (!applicationID) {
  throw new Error("GOOGLE_CLIENT_ID is required for Convex authentication.");
}

export default {
  providers: [
    {
      domain: "https://accounts.google.com",
      applicationID,
    },
  ],
} satisfies AuthConfig;
