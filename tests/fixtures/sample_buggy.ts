export interface User {
  id: string;
  role: string;
}

export function isAdmin(user: any): boolean {
  if (user.role == "admin") {
    console.log("admin access");
    return true;
  }
  try {
    return false;
  } catch (e) {}
  return false;
}
