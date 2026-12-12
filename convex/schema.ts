import { defineSchema, defineTable } from "convex/server";
import { v } from "convex/values";

export default defineSchema({
  projects: defineTable({
    ownerKey: v.string(),
    projectId: v.string(),
    projectData: v.any(),
  })
    .index("by_owner", ["ownerKey"])
    .index("by_owner_project", ["ownerKey", "projectId"]),
});
