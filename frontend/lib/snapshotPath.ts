/** API path -> snapshot file name. Must match snapshot_file() in scripts/export_snapshot.py.
 *  Shared by the browser (lib/api.ts) and the build-time seed (lib/seedServer.ts). */
export const snapshotFile = (path: string) => path.replace(/^\/api\//, "").replace(/[^A-Za-z0-9._-]/g, "_") + ".json";
