import subprocess


def protected(value, decrypt=False):
    # Windows DPAPI under the current user. Secrets travel over stdin, never argv.
    script = ("$s = ConvertTo-SecureString ([Console]::ReadLine()); "
              "[System.Net.NetworkCredential]::new('', $s).Password" if decrypt else
              "ConvertTo-SecureString ([Console]::ReadLine()) -AsPlainText -Force | ConvertFrom-SecureString")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                             "$ErrorActionPreference='Stop'; " + script],
                            input=value + "\n", text=True, capture_output=True, timeout=15,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode or not result.stdout.strip():
        raise ValueError("Windows could not access the saved credentials. Connect again.")
    return result.stdout.strip()
