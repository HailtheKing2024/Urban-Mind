import type { AuthConfig } from "convex/server";
import { env } from "./_generated/server";

export default {
  providers: [
    {
      domain: env.AUTH0_DOMAIN,
      applicationID: env.AUTH0_CLIENT_ID,
    },
  ],
} satisfies AuthConfig;
