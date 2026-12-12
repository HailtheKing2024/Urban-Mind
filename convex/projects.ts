import { mutation, query } from "./_generated/server";
import { v } from "convex/values";

async function authenticatedOwnerId(ctx: {
  auth: { getUserIdentity: () => Promise<{ tokenIdentifier: string } | null> };
}) {
  const identity = await ctx.auth.getUserIdentity();
  if (!identity) {
    throw new Error("Authentication is required.");
  }
  return identity.tokenIdentifier;
}

export const list = query({
  args: {},
  returns: v.array(v.any()),
  handler: async (ctx) => {
    const ownerId = await authenticatedOwnerId(ctx);
    const rows = await ctx.db
      .query("projects")
      .withIndex("by_owner_id", (q) => q.eq("ownerId", ownerId))
      .collect();
    return rows.map((row) => row.projectData);
  },
});

export const get = query({
  args: { projectId: v.string() },
  returns: v.any(),
  handler: async (ctx, args) => {
    const ownerId = await authenticatedOwnerId(ctx);
    const row = await ctx.db
      .query("projects")
      .withIndex("by_owner_id_project", (q) =>
        q.eq("ownerId", ownerId).eq("projectId", args.projectId),
      )
      .unique();
    return row?.projectData ?? null;
  },
});

export const save = mutation({
  args: { projectId: v.string(), project: v.any() },
  returns: v.any(),
  handler: async (ctx, args) => {
    const ownerId = await authenticatedOwnerId(ctx);
    if (typeof args.project !== "object" || args.project === null || args.project.id !== args.projectId) {
      throw new Error("Project payload does not match its identifier.");
    }

    const row = await ctx.db
      .query("projects")
      .withIndex("by_owner_id_project", (q) =>
        q.eq("ownerId", ownerId).eq("projectId", args.projectId),
      )
      .unique();
    if (row) {
      await ctx.db.patch(row._id, { projectData: args.project });
    } else {
      await ctx.db.insert("projects", {
        ownerId,
        projectId: args.projectId,
        projectData: args.project,
      });
    }
    return args.project;
  },
});

export const remove = mutation({
  args: { projectId: v.string() },
  returns: v.boolean(),
  handler: async (ctx, args) => {
    const ownerId = await authenticatedOwnerId(ctx);
    const row = await ctx.db
      .query("projects")
      .withIndex("by_owner_id_project", (q) =>
        q.eq("ownerId", ownerId).eq("projectId", args.projectId),
      )
      .unique();
    if (!row) return false;
    await ctx.db.delete(row._id);
    return true;
  },
});
