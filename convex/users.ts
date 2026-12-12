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

export const getProfile = query({
  args: {},
  returns: v.any(),
  handler: async (ctx) => {
    const ownerId = await authenticatedOwnerId(ctx);
    const row = await ctx.db
      .query("users")
      .withIndex("by_owner_id", (q) => q.eq("ownerId", ownerId))
      .unique();
    if (!row) return null;
    return { displayName: row.displayName ?? null, settings: row.settings ?? null };
  },
});

export const setProfile = mutation({
  args: {
    displayName: v.optional(v.string()),
    settings: v.optional(v.any()),
  },
  returns: v.any(),
  handler: async (ctx, args) => {
    const ownerId = await authenticatedOwnerId(ctx);
    let displayName = args.displayName?.trim() ?? null;
    if (displayName !== null && displayName.length === 0) {
      displayName = null;
    }
    if (displayName !== null && displayName.length > 40) {
      throw new Error("Display name must be 40 characters or fewer.");
    }

    const row = await ctx.db
      .query("users")
      .withIndex("by_owner_id", (q) => q.eq("ownerId", ownerId))
      .unique();

    let saved;
    if (row) {
      const patch: Record<string, unknown> = {};
      if (args.displayName !== undefined) patch.displayName = displayName;
      if (args.settings !== undefined) patch.settings = args.settings ?? null;
      if (Object.keys(patch).length > 0) {
        await ctx.db.patch(row._id, patch);
      }
      saved = { ...row, ...patch };
    } else {
      const id = await ctx.db.insert("users", {
        ownerId,
        displayName: args.displayName !== undefined ? displayName : undefined,
        settings: args.settings !== undefined ? args.settings ?? null : undefined,
      });
      saved = { _id: id, ownerId, displayName, settings: args.settings ?? null };
    }
    return { displayName: saved.displayName ?? null, settings: saved.settings ?? null };
  },
});
