```markdown
# Standard Write (Best)
### FILE:\s*(.*?)\n+```(?:\w+)?\s*\n(.*?)\n```

# Markdown Block (Fallback)
```(?:\w+)?\s*\n(.*?)\n```

# XML Tag (Legacy)
<write_file>(.*?)</write_file>