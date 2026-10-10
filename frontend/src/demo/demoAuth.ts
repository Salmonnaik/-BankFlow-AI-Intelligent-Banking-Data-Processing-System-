import { ApiError } from "@/services/api";
import type { LoginRequest, LoginResponse, Role, User } from "@/types";

/** Synthetic users for VITE_DEMO_MODE=true only. Never used against a real backend. */
const TOKEN_PREFIX = "demo-token:";

const DEMO_USERS: Record<Role, User> = {
  administrator: { id: "demo-admin", name: "Demo Administrator", email: "admin@bankflow.demo", role: "administrator" },
  operator: { id: "demo-operator", name: "Demo Operator", email: "operator@bankflow.demo", role: "operator" },
  viewer: { id: "demo-viewer", name: "Demo Viewer", email: "viewer@bankflow.demo", role: "viewer" },
};

const roleByEmail = new Map<string, Role>(
  Object.values(DEMO_USERS).map((user) => [user.email, user.role]),
);

export const DEMO_EMAILS = Object.values(DEMO_USERS).map((user) => user.email);

export const demoAuth = {
  async login({ email }: LoginRequest): Promise<LoginResponse> {
    const role = roleByEmail.get(email.trim().toLowerCase());
    if (!role) throw new ApiError("Use one of the demo accounts listed below.", 400, "DEMO_UNKNOWN_USER");
    return { access_token: `${TOKEN_PREFIX}${role}`, token_type: "bearer", expires_in: 3600, user: DEMO_USERS[role] };
  },
  async me(token: string): Promise<User> {
    const user = DEMO_USERS[token.replace(TOKEN_PREFIX, "") as Role];
    if (!user) throw new ApiError("Demo session is invalid.", 401, "DEMO_INVALID_SESSION");
    return user;
  },
};
