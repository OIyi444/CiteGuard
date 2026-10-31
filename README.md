# CiteGuard — Development Guide

CiteGuard is a web-based application developed using Python, Flask, HTML, CSS, JavaScript, and MySQL. The project supports checking academic citations and reference lists using APA 7th Edition and IEEE referencing styles.

This README documents the local development environment, application startup, and basic testing procedures.

## 1. Development Environment

- **Programming Language:** Python 3.12
- **Backend Framework:** Flask
- **Frontend:** HTML, CSS, JavaScript
- **Database:** MySQL 8.4
- **Database Connector:** mysql-connector-python
- **IDE:** Visual Studio Code
- **External API:** Crossref API (planned for citation verification)

The project currently uses the following folder structure:

```text
Codings/
├── .venv/
├── CiteGuard/
│   ├── app.py
│   ├── db.py
│   ├── .env
│   ├── .gitignore
│   ├── templates/register.html
│   ├── static/register.css
│   ├── static/register.js
│   ├── test_db_connection.py
│   └── tests/
└── practice/
    └── Flask_Practice/
```

## 2. Python Interpreter Configuration

The project uses Python 3.12.14 through a Virtual Environment (`.venv`).

**Current Python Interpreter Path:**

```text
C:\Users\Admin\OneDrive\文件\Desktop\FYP\Codings\.venv\Scripts\python.exe
```

### Selecting the Interpreter in VS Code

1. Open the CiteGuard project in VS Code.
2. Press **Ctrl + Shift + P** to open the Command Palette.
3. Search for **Python: Select Interpreter**.
4. Select **Enter interpreter path...** if the correct environment is not listed.
5. Enter the Python Interpreter path shown above.
6. Confirm that VS Code is using Python 3.12.14.

**Important:** If `flask`, `mysql.connector`, or `dotenv` has yellow warning underlines, check the selected Python Interpreter first.

The interpreter path is specific to the current Windows computer. It may need to be updated if the project is moved.

### Optional VS Code Workspace Settings

The following configuration can be placed in `.vscode/settings.json`:

```json
{
    "python.defaultInterpreterPath": "C:\\Users\\Admin\\OneDrive\\文件\\Desktop\\FYP\\Codings\\.venv\\Scripts\\python.exe",
    "python.terminal.useEnvFile": true,
    "files.exclude": {
        "**/__pycache__": true,
        "**/*.pyc": true
    }
}
```

This defines the preferred interpreter for a new workspace selection and hides Python cache files in the Explorer. If VS Code has already stored a different interpreter selection, use **Python: Select Interpreter** to change it manually.

## 3. Install Dependencies

Open a Terminal in the `CiteGuard` folder.

Install the required Python Packages:

```powershell
..\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

The Virtual Environment is located in the parent `Codings` folder.

Do not use a different Python installation when installing project dependencies.

## 4. Environment Configuration

Create a `.env` file in the application folder if one does not already exist.

Required Database Settings:

```dotenv
DB_HOST=127.0.0.1
DB_PORT=3306
DB_NAME=citeguard_db
DB_USER=citeguard_app
DB_PASSWORD=your_local_database_password
SECRET_KEY=your_private_random_session_key
SESSION_COOKIE_SECURE=false
```

Replace the password placeholder with the password assigned to the `citeguard_app` account.
Keep `SECRET_KEY` private. `SESSION_COOKIE_SECURE=false` is for local HTTP only;
use `true` when the application is served over HTTPS.

**Security Notes:**

- Never commit `.env` to GitHub.
- Do not store database passwords directly in Python Source Code.
- Use the dedicated `citeguard_app` account rather than MySQL `root`.
- Existing Environment Variables can take precedence over values loaded from `.env`. Check these variables if database authentication fails.

## 5. Run the Flask Application

Open a Terminal in the application folder.

For the current structure, run:

```powershell
..\.venv\Scripts\python.exe -m flask --app app run --debug
```

When Flask starts successfully, the Terminal should display:

```text
* Running on http://127.0.0.1:5000
```

Open the following URL in a browser:

http://127.0.0.1:5000/

The current starter application returns:

```text
CiteGuard is running
```

Keep the Terminal open while using the application.

Open `http://127.0.0.1:5000/register` for Phase 2 registration. The form uses
username, email, password, and password confirmation. A successful submission
creates a row in `StudentAccount` with a password hash. It then redirects to
Sign In and shows a small success message. Open `http://127.0.0.1:5000/login`
for local username/email and password sign in. Successful sign in opens the
protected `/home` page. Choose a DOCX or selectable-text PDF (up to 10 MB),
select APA 7th Edition or IEEE Style, then press **Extract Text**. The page
reports extraction status only; citation checking and reports are not yet
implemented. Uploaded documents are processed temporarily and are not saved.
Scanned or image-only PDFs are rejected because OCR is not implemented.
Safety limits also reject PDFs over 500 pages, DOCX packages expanding beyond
50 MB, PDF content streams over 20 MB decoded or 4 MB of page content,
and documents with more than 5 million extracted characters.
Logout uses the button on the Home page.

To stop Flask, press **Ctrl + C** in the Terminal.

**Note:** Debug Mode should only be used for local development, not production deployment.

## 6. Run Tests

### Automated Unit Tests

Run from the application folder:

```powershell
..\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

These tests check the existing routes and the upload/text extraction flow.
By default, registration tests use a replacement database connection, so they
do not add or delete rows in the real MySQL database.

To also test real MySQL registration followed by login, run in PowerShell:

```powershell
$env:RUN_REAL_DB_TESTS = '1'
..\.venv\Scripts\python.exe -B -m unittest discover -s tests -p test_registration.py -v
Remove-Item Env:RUN_REAL_DB_TESTS
```

The integration test uses a unique temporary account and removes only that
account when it finishes.

### MySQL Connection Test

```powershell
..\.venv\Scripts\python.exe test_db_connection.py
```

This test connects to the existing `citeguard_db` database and checks whether the required tables exist.

The connection check does not create, modify, or delete database tables.

## 7. Common Issues

### Yellow Warning Underlines in VS Code

**Possible cause:** VS Code is using an incorrect Python Interpreter.

**Solution:** Press **Ctrl + Shift + P**, select **Python: Select Interpreter**, and choose the project Virtual Environment.

### `python` or `py` Is Not Recognized

The Windows Terminal may not be configured to locate Python through PATH.

Use the Python executable inside the project's Virtual Environment instead:

```powershell
..\.venv\Scripts\python.exe --version
```

This command assumes the Terminal is in the `CiteGuard` folder.

### ERR_CONNECTION_REFUSED

**Possible cause:** The Flask Development Server is not running.

**Solution:** Start Flask using the command in Section 5 and leave the Terminal open.

### MySQL Error 1045 — Access Denied

**Possible cause:** MySQL rejected the supplied credentials or account connection.

Check the database username, password, host, and Environment Variables.

Do not reset MySQL accounts or modify permissions without identifying the cause.

### Python Cache Files

Python may automatically create `__pycache__` folders and `.pyc` files.

These are generated cache files and do not need to be edited. They can be excluded using `.gitignore` and hidden through VS Code settings.

## 8. Development Notes

- Keep the CiteGuard application in a single project folder across development phases.
- Use `Flask_Practice` separately for learning and experimentation.
- Preserve the existing MySQL database schema unless a design change has been reviewed and approved.
- Implement features incrementally and test each completed function.
- Keep application code consistent with the confirmed CiteGuard Functional Requirements, Non-Functional Requirements, and System Design.
- Update this README when the project structure or startup procedure changes.
