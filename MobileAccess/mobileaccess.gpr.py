register(
    GRAMPLET,
    id="Mobile Access",
    name=_("Mobile Access"),
    description=_("Shares the open family tree with the Android app gwAnd, on this computer or in the home network "
                  "(preview). Changes from the phone arrive as proposals and are saved only after confirmation."),
    version="0.1.0",
    gramps_target_version="6.0",
    status=EXPERIMENTAL,
    fname="mobileaccess.py",
    height=200,
    gramplet="MobileAccessGramplet",
    gramplet_title=_("Mobile Access"),
)
