import { defineApp } from "convex/server";
import { v } from "convex/values";

const app = defineApp({
  env: {
    AUTH0_DOMAIN: v.string(),
    AUTH0_CLIENT_ID: v.string(),
  },
});

export default app;
