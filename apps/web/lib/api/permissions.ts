/** True when `perms` grants `permission`. The owner role carries the wildcard "*", which grants every permission
 * (backend require_permissions does the same); never match permission names exactly without this helper. */
export function can(perms: readonly string[] | null | undefined, permission: string): boolean {
  return !!perms && (perms.includes("*") || perms.includes(permission));
}
