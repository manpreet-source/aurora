import type { ISODateTime, UUID } from "./common";

export interface TenantOut {
  id: UUID;
  name: string;
  slug: string;
}
export interface UserOut {
  id: UUID;
  tenant_id: UUID;
  email: string;
  display_name: string;
  roles: string[];
  is_active: boolean;
  last_login_at: ISODateTime | null;
  created_at: ISODateTime;
}
export interface RegisterIn {
  email: string;
  password: string;
  display_name: string;
  tenant_name: string;
}
export interface LoginIn {
  email: string;
  password: string;
}
export interface SessionOut {
  user: UserOut;
  tenant: TenantOut;
  permissions: string[];
  expires_at: ISODateTime;
  csrf_token: string;
}
export type MeOut = SessionOut;
export interface PasswordChangeIn {
  current_password: string;
  new_password: string;
}
export interface UserCreate {
  email: string;
  password: string;
  display_name: string;
  roles?: string[];
}
export interface UserUpdate {
  display_name?: string | null;
  is_active?: boolean | null;
}

// rbac
export interface PermissionOut {
  key: string;
  description: string;
}
export interface RoleOut {
  id: UUID | null;
  name: string;
  description: string;
  permissions: string[];
  builtin: boolean;
}
export interface RoleCreate {
  name: string;
  description?: string;
  permissions: string[];
}
export interface RoleUpdate {
  description?: string | null;
  permissions?: string[] | null;
}
export interface UserRolesIn {
  roles: string[];
}
export interface UserRolesOut {
  user_id: UUID;
  roles: string[];
  permissions: string[];
}
