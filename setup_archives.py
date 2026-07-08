import os

def create_archive_folders():
    base_projects_dir = "projects"
    
    if not os.path.exists(base_projects_dir):
        print(f"Directory '{base_projects_dir}' not found.")
        return

    # Iterate over directories in projects/
    for projectName in os.listdir(base_projects_dir):
        projectPath = os.path.join(base_projects_dir, projectName)
        
        if os.path.isdir(projectPath):
            archivePath = os.path.join(projectPath, "archive")
            
            if not os.path.exists(archivePath):
                try:
                    os.makedirs(archivePath)
                    print(f"✅ Created archive in: {projectName}")
                    
                    # Create a README in the archive so it's not empty
                    readmePath = os.path.join(archivePath, "README.md")
                    with open(readmePath, 'w') as f:
                        f.write("# Archive\n\nStore deprecated code here. This folder is ignored by the AI agent.")
                        
                except Exception as e:
                    print(f"❌ Failed to create archive in {projectName}: {e}")
            else:
                print(f"ℹ️  Archive already exists in: {projectName}")

if __name__ == "__main__":
    create_archive_folders()