export default {
  common: {
    back: "Back",
    retry: "Retry",
    download: "Download",
    install: "Install",
    installed: "Installed",
    offline: "Offline",
    connected: "Connected",
    loadError: "Failed to load",
    unknownError: "Unknown error",
    variable: "Variable",
    cancel: "Cancel",
  },
  sidebar: {
    library: "Library",
    allFonts: "All fonts",
    categories: "Categories",
    manage: "Manage",
    duplicates: "Duplicates",
    trash: "Trash",
    upload: "Upload",
    settings: "Settings",
    collapse: "Collapse",
    openSidebar: "Open sidebar",
    reconnecting: "Reconnecting…",
  },
  window: {
    close: "Close",
    minimize: "Minimize",
    zoom: "Zoom",
  },
  categories: {
    serif: "Serif",
    "sans-serif": "Sans-serif",
    monospace: "Monospace",
    display: "Display",
    handwriting: "Handwriting",
    symbol: "Symbol",
  },
  theme: {
    label: "Theme",
    light: "Light",
    dark: "Dark",
    system: "System",
    aria: "Theme",
    quickSwitch: "Light / dark",
  },
  toolbar: {
    preview: "Preview",
    typeSomething: "Type something…",
    search: "Search…",
    specimen: "Specimen",
    list: "List",
    familyCount: "{n} family | {n} families",
  },
  fonts: {
    noFontsFound: "No fonts found",
    adjustFilters: "Adjust the filters",
    loadError: "Failed to load",
    styleCount: "{n} style | {n} styles",
    installedOnCount: "Installed on {n} of your {total} machines",
  },
  fontDetail: {
    trash: "Move to trash",
    trashTitle: "Move “{name}” to the trash?",
    trashConfirm:
      "The font leaves the library but stays in the Trash, where you can restore it. Macs uninstall it only if “Propagate deletions” is on for that device.",
    trashFailed: "Could not move the font to the trash: {error}",
    openDetails: "View details",
    cannotLoad: "Could not load the font.",
    fonts: "Fonts",
    preview: "Preview",
    inputPlaceholder: "Type something…",
    waterfall: "Waterfall",
    metadata: "Metadata",
    designer: "Designer",
    foundry: "Foundry",
    version: "Version",
    license: "License",
    format: "Format",
    size: "Size",
    hash: "Hash",
    weight: "Weight",
    width: "Width",
    style: "Style",
    italic: "Italic",
    oblique: "Oblique",
    glyphs: "Glyphs",
    description: "Description",
    import: "Import",
    importDate: "Import date",
    source: "Source",
    importedFrom: "Imported from",
    languages: "Languages",
    classification: {
      serif: "Serif",
      "sans-serif": "Sans-serif",
      monospace: "Monospace",
      display: "Display",
      handwriting: "Handwriting",
      symbol: "Symbol",
    },
    sources: {
      upload: "Web upload",
      local_scan: "Agent (local scan)",
      google_fonts: "Google Fonts",
    },
  },
  auth: {
    setupTitle: "Welcome to FontSync",
    setupSubtitle: "Create the administrator account for this server.",
    loginSubtitle: "Sign in to continue.",
    inviteSubtitle: "Create your account: your email and a password.",
    inviteSubtitleFixed: "Choose the password for {email}.",
    email: "Email",
    password: "Password",
    newPassword: "Password",
    confirmPassword: "Confirm password",
    passwordHint: "At least {n} characters.",
    createAdmin: "Create account",
    acceptInvite: "Create my account",
    signIn: "Sign in",
    forgotPassword: "Forgot your password? Ask the administrator to reset it.",
    errors: {
      badCredentials: "Wrong email or password.",
      tooManyAttempts: "Too many attempts. Try again in a minute.",
      passwordTooShort: "The password must be at least {n} characters.",
      passwordMismatch: "The two passwords differ.",
      invitationInvalid: "This invitation is invalid or has expired.",
      unreachable: "Server unreachable. Check the URL and your network.",
    },
  },
  account: {
    title: "My account",
    signedInAs: "Signed in as {email}",
    roleAdmin: "Administrator",
    roleMember: "Member",
    changePassword: "Change password",
    currentPassword: "Current password",
    newPassword: "New password",
    save: "Save",
    passwordChanged: "Password changed. Your other sessions were signed out.",
    logout: "Sign out",
    sessions: "My sessions",
    sessionsDesc:
      "Each browser and each Mac has its own session. Revoke the ones you don't recognize.",
    browser: "Browser",
    mac: "Mac",
    thisSession: "This session",
    lastUsed: "Last active: {date}",
    revoke: "Revoke",
    revokeOtherBrowsers: "Sign out other browsers ({n})",
    noSessions: "No other session.",
  },
  removals: {
    title: "Fonts removed from my Macs",
    desc: "Fonts you deleted on one of your Macs. They stay in the shared library, but your Macs no longer reinstall them. Those with “Follow my deletions” turned on uninstall them.",
    empty: "No removed fonts.",
    removedFrom: "Removed from {device} on {date}",
    removedOn: "Removed on {date}",
    pendingTitle:
      "{n} removal awaiting confirmation | {n} removals awaiting confirmation",
    pendingDesc:
      "One of your Macs lost many fonts at once. To be safe, your other Macs only uninstall them once you confirm.",
    confirm: "Confirm",
    pending: "Pending",
    undo: "Put back",
  },
  users: {
    title: "Accounts",
    desc: "Every account shares the same library. Each one manages its own Macs.",
    you: "you",
    disabled: "Disabled",
    devices: "{n} Mac | {n} Mac | {n} Macs",
    makeAdmin: "Make administrator",
    makeMember: "Make member",
    disable: "Disable",
    enable: "Enable",
    resetPassword: "Reset password",
    resetPasswordDesc:
      "Every session of {email} will be signed out. Send them the new password.",
    inviteDesc:
      "They enter their email and choose a password. The link works once and stays valid for 7 days.",
    createInvite: "Create an invitation link",
    inviteLink: "Invitation link, to copy and send:",
    linkCreated: "Link created on {date}",
    copy: "Copy",
    copied: "Copied",
    pending: "Pending invitations",
    expires: "Expires on {date}",
    cancelInvite: "Cancel",
    cancel: "Cancel",
    confirm: "Confirm",
  },
  settings: {
    title: "Settings",
    subtitle: "Configure your FontSync instance.",
    appearance: "Appearance",
    theme: "Theme",
    themeDesc: "Choose the light, dark, or system appearance.",
    language: "Language",
    languageDesc: "Choose the interface language.",
    server: "Server",
    serverUrl: "Server URL",
    websocket: "WebSocket",
    wsConnected: "Connected",
    wsConnecting: "Connecting…",
    wsDisconnected: "Disconnected",
    version: "Version",
    updateServer: "Update server",
    // The update recreates the very container serving this page. The wait is
    // normal and has to be said, or it reads as a crash.
    updateRestarting:
      "The server is being replaced. This page reconnects on its own — it can take a minute.",
    updateDone: "Server updated — now running {version}.",
    updateAlreadyCurrent: "Already on the latest published image.",
    updateTimeout:
      "The server has not come back yet. It may still be starting; reload in a moment, or check the container on your NAS.",
    updateNotConfigured:
      "Updating from here is not set up on this server. Add the watchtower service from the deployment compose file, or update manually.",
    backups: "Backups",
    backupsDisabled:
      "Automatic backups are turned off on this server (BACKUP_DIR is not set).",
    backupsLast: "Latest database snapshot: {date} ({size}).",
    backupsNone: "No database snapshot yet.",
    backupsMirror:
      "Font mirror: {date} — {copied} copied, {repaired} repaired, {failed} failed.",
    backupsStale:
      "No database backup in more than 36 hours. Check the backup folder and the server logs.",
    backupsNeverOk:
      "No database snapshot has succeeded yet. Check the backup folder and the server logs.",
    backupsError: "The last backup failed: {error}",
    backupsMirrorFailed:
      "{n} font could not be copied to the mirror. See the server logs. | {n} fonts could not be copied to the mirror. See the server logs.",
    agent: "Sync agent",
    agentDesc:
      "The FontSync agent runs in the background on your Mac. It automatically detects newly installed fonts and syncs them with the server.",
    downloadAgent: "Download FontSync.app for macOS",
    agentSoon: "The agent download will be available soon.",
  },
  devices: {
    title: "Devices",
    desc: "Machines connected to your FontSync library.",
    none: "No registered device.",
    installHint: "Install the FontSync agent on a machine to get started.",
    connected: "Connected",
    connectedOverdue: "Connected — last sync {time}",
    connectedNeverSynced: "Connected — no sync recorded",
    seenAgo: "Seen {time}",
    never: "never",
    justNow: "just now",
    minutesAgo: "{n} min ago",
    hoursAgo: "{n} h ago",
    daysAgo: "{n} d ago",
    rescan: "Re-scan",
    autoPush: "Auto push",
    autoPushDesc: "Sends new fonts to the server",
    autoPull: "Auto pull",
    autoPullDesc: "Installs server fonts on this device",
    // Deliberately worded as a two-way exchange, and kept apart from push/pull:
    // this is the only setting that can make a file disappear.
    propagateDeletions: "Follow my deletions",
    propagateDeletionsDesc:
      "Uninstalls from this Mac the fonts you delete on your other Macs. Off by default: without it, no file is ever erased here. Neither the library trash nor another account, admin included, ever removes a font from this Mac.",
    delete: "Remove device",
    deleteTitle: "Remove “{name}”?",
    deleteConfirm:
      "The device leaves this list. Nothing is erased: your fonts stay on the server and on the machine. If its agent is still running, it will reappear at its next sync — to remove it for good, uninstall the agent on that machine first.",
    watchedFolders: "Watched folders",
    // Agent ≤ 0.1.2: it does not announce its capabilities (B-32, M-32).
    agentTooOld:
      "Agent too old: deletions made on this Mac are not tracked. Update the FontSync app on this Mac.",
    agentTooOldAction:
      "This Mac's agent is too old for this action. Update the FontSync app.",
  },
  duplicates: {
    title: "Duplicates",
    subtitle:
      "The same font under several filenames. Each name yields a different checksum, so import-time deduplication never sees them — they are found here on the face's real identity: typographic family and style.",
    none: "No duplicates.",
    noneDesc: "{n} font examined. | {n} fonts examined.",
    summary:
      "{files} redundant file across {faces} face, {size} to reclaim. | {files} redundant files across {faces} faces, {size} to reclaim.",
    // State the rule, not just the number: the rule is what you review here —
    // group by group would take hours.
    rule: "For each face the most complete file is kept, an installable format (OTF, TTF) coming before a web font — a variable font or a collection always wins, since it carries styles the others don't.",
    reversible:
      "Nothing is erased from the server: files go to the trash, one click away from being restored for as long as you haven't emptied it. A restored font is reinstalled only on devices with “Auto pull”.",
    protectedSummary:
      "{n} redundant file is kept: it is its face's only copy on {devices}, which has “Propagate deletions” but not “Auto pull” — removing it would erase it there and install nothing back. Turning auto pull on for that device would make it removable. | {n} redundant files are kept: each is its face's only copy on {devices}, which have “Propagate deletions” but not “Auto pull” — removing them would erase them there and install nothing back. Turning auto pull on for those devices would make them removable.",
    protectedOn: "Kept (only copy on {devices}):",
    doneProtected:
      "{n} redundant file was kept: its face's only copy on a device. | {n} redundant files were kept: their face's only copy on a device.",
    resolve: "Move {n} file to trash | Move {n} files to trash",
    review: "What will be removed",
    showing: "Showing {shown} of {total} faces",
    kept: "Kept:",
    exclude: "Keep",
    include: "Remove",
    doneTitle: "{n} file moved to trash. | {n} files moved to trash.",
    doneDesc:
      "{size} will be reclaimed when you empty the trash. Until then everything is restorable.",
    seeTrash: "Open the trash",
  },

  trash: {
    title: "Trash",
    subtitle:
      "Deleted fonts stay here until you restore them or empty the trash.",
    deletedFonts: "Deleted fonts",
    none: "The trash is empty.",
    restore: "Restore",
    empty: "Empty trash",
    deletedOn: "Deleted {date}",
    // Emptying is irreversible and the gesture does not say so on its own. The
    // note about fingerprints stays: without it, "the font came back by itself"
    // reads as a bug rather than as what makes a deletion stick.
    emptyExplainer:
      "Emptying permanently removes the files from storage: those fonts leave the trash and can no longer be restored. FontSync keeps their fingerprint — without it they would come back the next time a machine that still has the file syncs. Deletions awaiting review are not emptied.",
    emptyDone:
      "{n} file removed from storage. | {n} files removed from storage.",
    emptyRetained:
      "{n} deletion awaiting review was not emptied: confirm it or restore it. | {n} deletions awaiting review were not emptied: confirm them or restore them.",
    restoreAutoPullNote:
      "Restoring puts the font back in the library. These devices have auto pull off and will not reinstall it: {devices}.",
    pendingTitle:
      "{n} deletion awaiting review | {n} deletions awaiting review",
    pendingDesc:
      "A previous version of FontSync took these fonts out of the library after a device lost many of them at once. Confirm to be able to empty the trash, or restore them. No Mac will uninstall them.",
    confirmPending: "Confirm",
    awaitingArbitration: "Awaiting review",
    summary: "{n} font in the trash, {size}. | {n} fonts in the trash, {size}.",
    emptyConfirmTitle: "Empty the trash?",
    emptyConfirmDesc:
      "{n} file will be permanently removed from storage and can no longer be restored. | {n} files will be permanently removed from storage and can no longer be restored.",
  },
  upload: {
    trigger: "Upload",
    title: "Upload fonts",
    acceptedFormats: "Accepted formats: TTF, OTF, TTC, WOFF, WOFF2.",
    uploading: "Uploading…",
    dropHint: "Drag your files or a folder, or click",
    imported: "{n} font imported. | {n} fonts imported.",
    duplicates:
      "{n} already present (skipped). | {n} already present (skipped).",
  },
  deviceInstall: {
    devices: "Devices",
    title: "Per-device installation",
    descSingle: "Sync this font to your connected machines.",
    descMulti: "Sync these {n} fonts to your connected machines.",
    mirrorNote:
      "Fonts sync as a mirror based on each device's “auto pull” setting. Per-device uninstall is coming in a future version.",
    none: "No registered device.",
    present: "Present on the device",
    disabledHere: "Disabled on this device",
    disabledPartially: "Disabled on some styles",
    toggleActive: "Active on this device",
    notInstalledSingle: "Not installed",
    notInstalledMulti: "Not installed",
    installedOn: "Installed on {date}",
    // Normally the font shows up within seconds; if macOS's index has gone
    // stale, the agent has it rebuilt and that takes longer. The message covers
    // both cases without promising a delay that usually doesn't happen — and
    // without letting the wait read as a failure.
    indexing: "Installing",
    indexingHint:
      "The file is copied. If it doesn't show up right away, macOS is rebuilding its font index — allow up to a minute.",
  },
};
