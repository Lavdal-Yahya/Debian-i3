// Test-only SSDT. QEMU's null parallel port models the charger switch.
// No physical I/O is passed through to the guest.
DefinitionBlock ("", "SSDT", 2, "MBTEST", "POWER", 1)
{
    Scope (\_SB)
    {
        Device (BAT1)
        {
            Name (_HID, EisaId ("PNP0C0A"))
            Name (_UID, One)
            Name (_STA, 0x1F)
            Name (_BIF, Package () {
                One, 5000, 4800, One, 11500, 500, 200, One, One,
                "Virtual battery", "0001", "LION", "MBTEST"
            })
            Name (_BST, Package () { One, 500, 4200, 11500 })
        }
        Device (ACAD)
        {
            Name (_HID, "ACPI0003")
            Name (_STA, 0x0F)
            OperationRegion (PRT0, SystemIO, 0x0378, One)
            Field (PRT0, ByteAcc, NoLock, Preserve) { PLUG, 8 }
            Method (_PSR, 0) { Return (LEqual (PLUG, One) & One) }
        }
    }
}
