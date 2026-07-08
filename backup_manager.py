import os
import shutil

def create_rolling_backup(file_path, project_root, max_versions=10):
    """
    Creates a rolling backup of the specified file in .backups/
    Preserves directory structure.
    Rotates existing backups: v1->v2, v2->v3 ... v9->v10.
    """
    if not os.path.exists(file_path):
        return

    try:
        # 1. Determine Paths
        rel_path = os.path.relpath(file_path, project_root)
        backup_root = os.path.join(project_root, ".backups")
        
        # Mirror the directory structure
        file_dir = os.path.dirname(rel_path)
        backup_dir = os.path.join(backup_root, file_dir)
        
        if not os.path.exists(backup_dir):
            os.makedirs(backup_dir)

        filename = os.path.basename(file_path)
        name, ext = os.path.splitext(filename)

        # 2. Rotate Existing Backups (Shift Right)
        # Work backwards from max_versions - 1 down to 1
        for i in range(max_versions - 1, 0, -1):
            curr_ver = os.path.join(backup_dir, f"{name}_v{i}{ext}")
            next_ver = os.path.join(backup_dir, f"{name}_v{i+1}{ext}")
            
            if os.path.exists(curr_ver):
                # If v10 exists, it gets overwritten by v9 moving to v10
                shutil.move(curr_ver, next_ver)

        # 3. Create New Backup (Current -> v1)
        dest = os.path.join(backup_dir, f"{name}_v1{ext}")
        shutil.copy2(file_path, dest)
        
        # print(f"Backup created: {os.path.relpath(dest, project_root)}")

    except Exception as e:
        print(f"Warning: Failed to create rolling backup for {file_path}: {e}")