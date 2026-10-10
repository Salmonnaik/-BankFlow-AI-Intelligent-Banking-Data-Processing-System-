import type { Role } from "@/types";

/** UI-level gating only. The backend must enforce every one of these. */
export const PERMISSIONS = {
  "files:upload": ["administrator", "operator"],
  "files:retry": ["administrator", "operator"],
  "files:export": ["administrator", "operator", "viewer"],
  "corrections:review": ["administrator", "operator"],
  "audit:view": ["administrator", "operator"],
  "settings:manage": ["administrator"],
} as const satisfies Record<string, readonly Role[]>;

export type Permission = keyof typeof PERMISSIONS;

export function can(role: Role | null | undefined, permission: Permission): boolean {
  if (!role) return false;
  return (PERMISSIONS[permission] as readonly Role[]).includes(role);
}

export const ROLE_LABELS: Record<Role, string> = {
  administrator: "Administrator",
  operator: "Operator",
  viewer: "Viewer",
};
