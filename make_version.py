"""Windows version resource for Anshlif.exe (Properties -> Details). usage: python make_version.py 2.15 version.txt"""
import sys

v = (sys.argv[1] if len(sys.argv) > 1 else "2.0").split(".")
nums = tuple(int(x) for x in (v + ["0", "0", "0"])[:4])
ver = ".".join(map(str, nums))
TEXT = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'Rustamov_Oybek'),
      StringStruct('FileDescription', 'Anshlif - analiz rudnyh shlifov'),
      StringStruct('FileVersion', '{ver}'),
      StringStruct('InternalName', 'Anshlif'),
      StringStruct('LegalCopyright', '(c) 2026 Rustamov_Oybek. Разработчик: Rustamov_Oybek'),
      StringStruct('OriginalFilename', 'Anshlif.exe'),
      StringStruct('ProductName', 'Anshlif'),
      StringStruct('ProductVersion', '{ver}'),
      StringStruct('Comments', 'Разработчик: Rustamov_Oybek')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)"""
out = sys.argv[2] if len(sys.argv) > 2 else "version.txt"
open(out, "w", encoding="utf-8").write(TEXT)  # UTF-8 файл: русские строки не зависят от кодировки консоли Windows
