import { mutation, query } from "./_generated/server";
import { v } from "convex/values";

export const list = query({
  args: { ownerKey: v.string() },
  returns: v.array(v.any()),
  handler: async (ctx, args) => {
    const rows = await ctx.db
      .query("projects")
      .withIndex("by_owner", (q) => q.eq("ownerKey", args.ownerKey))
      .collect();
    return rows.map((row) => row.projectData);
  },
});

export const get = query({
  args: { ownerKey: v.string(), projectId: v.string() },
  returns: v.any(),
  handler: async (ctx, args) => {
    const row = await ctx.db
      .query("projects")
      .withIndex("by_owner_project", (q) =>
        q.eq("ownerKey", args.ownerKey).eq("projectId", args.projectId),
      )
      .unique();
    return row?.projectData ?? null;
  },
});

export const save = mutation({
  args: { ownerKey: v.string(), projectId: v.string(), project: v.any() },
  returns: v.any(),
  handler: async (ctx, args) => {
    if (args.ownerKey.length < 32) {
      throw new Error("Project workspace key must contain at least 32 characters.");
    }
    if (typeof args.project !== "object" || args.project === null || args.project.id !== args.projectId) {
      throw new Error("Project payload does not match its identifier.");
    }

    const row = await ctx.db
      .query("projects")
      .withIndex("by_owner_project", (q) =>
        q.eq("ownerKey", args.ownerKey).eq("projectId", args.projectId),
      )
      .unique();
    if (row) {
      await ctx.db.patch(row._id, { projectData: args.project });
    } else {
      await ctx.db.insert("projects", {
        ownerKey: args.ownerKey,
        projectId: args.projectId,
        projectData: args.project,
      });
    }
    return args.project;
  },
});

export const remove = mutation({
  args: { ownerKey: v.string(), projectId: v.string() },
  returns: v.boolean(),
  handler: async (ctx, args) => {
    if (args.ownerKey.length < 32) {
      throw new Error("Project workspace key must contain at least 32 characters.");
    }
    const row = await ctx.db
      .query("projects")
      .withIndex("by_owner_project", (q) =>
        q.eq("ownerKey", args.ownerKey).eq("projectId", args.projectId),
      )
      .unique();
    if (!row) return false;
    await ctx.db.delete(row._id);
    return true;
  },
});
