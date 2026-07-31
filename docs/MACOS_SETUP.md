# macOS Setup

Use Python 3.11, Java 17 and at least 8 GB free disk space.

```bash
brew install python@3.11 openjdk@17
bash scripts/setup_macos.sh
source venv/bin/activate
export JAVA_HOME=$(/usr/libexec/java_home -v 17)
python run_system.py --reset-active-state
```
