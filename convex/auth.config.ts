import type { AuthConfig } from "convex/server";

const providers: NonNullable<AuthConfig["providers"]> = [];

if (process.env.GOOGLE_CLIENT_ID) {
  providers.push({
    domain: "https://accounts.google.com",
    applicationID: process.env.GOOGLE_CLIENT_ID,
  });
}

if (process.env.AUTH0_DOMAIN && process.env.AUTH0_CLIENT_ID) {
  providers.push({
    domain: process.env.AUTH0_DOMAIN,
    applicationID: process.env.AUTH0_CLIENT_ID,
  });
}

if (providers.length === 0) {
  throw new Error(
    "GOOGLE_CLIENT_ID or AUTH0_DOMAIN and AUTH0_CLIENT_ID are required for Convex authentication.",
  );
}

export default {
  providers,
} satisfies AuthConfig;
