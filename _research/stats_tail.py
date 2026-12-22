s = open("stats_all.py", encoding="utf-8").read()
i = s.index('print("="*60, "\\nop0x0e:")')
j = s.index('print("="*60, "\\nop0x10 samples:")')
k = s.index('print("="*60, "\\nop0x0c key stats:")')
hdr = s[:s.index("# per-op key/blob lengths")]
exec(hdr + "\n" + s[i:j] + "\n" + s[k:])
