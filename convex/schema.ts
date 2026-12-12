import { defineSchema, defineTable } from "convex/server";
import { v } from "convex/values";

export default defineSchema({
  projects: defineTable({
    ownerKey: v.optional(v.string()),
    ownerId: v.optional(v.string()),
    projectId: v.string(),
    projectData: v.any(),
  })
    .index("by_owner", ["ownerKey"])
    .index("by_owner_project", ["ownerKey", "projectId"])
    .index("by_owner_id", ["ownerId"])
    .index("by_owner_id_project", ["ownerId", "projectId"]),
  users: defineTable({
    ownerId: v.string(),
    displayName: v.optional(v.string()),
    settings: v.optional(v.any()),
  }).index("by_owner_id", ["ownerId"]),
});
