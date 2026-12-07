# Security

## Reporting a vulnerability

Please do not open a public issue. Use **Security → Report a vulnerability** on the
[GitHub repository](https://github.com/Mahdi-hasan-shuvo/ctkstudio/security). Fixes are made to the latest version.

## What to expect from the tool

- **Preview runs the project's custom code** with your user permissions, like any Python script. It is a separate
  process, not a sandbox. Read the Custom Code tab before previewing a project from someone you do not trust.
- **Opening a project** runs none of its custom code. Widget properties are turned into CustomTkinter calls to draw the
  canvas. A way to make a property execute something else would be a vulnerability, so please report it.
- **Importing a `.py` file** parses it and never executes it.
- CTk Studio makes no network requests and collects no data.
