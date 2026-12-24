# Communication

The game talks to other consoles in three ways: local wireless between
cartridges, local wireless with consoles that have no cartridge (download
play), and the Nintendo Wi-Fi Connection over the internet. Addresses are for
the `us` release. Names are those of `annotations/us/net.txt`;
`python3 tools/look.py us NAME` shows the code and the note that goes with it.

## Where the code is

| address | names | what |
|---|---|---|
| `0200589C` | `BlockTransfer_` | files sent in numbered blocks to several consoles |
| `02007120` | `DownloadParent_`, `DownloadBeacon_`, `DownloadChild_`, `DownloadFile_` | download play library |
| `0204BA8C` | `RemoteFs_` | files read from the parent's card |
| `0204DB6C` | `LocalNet_` | the game's local wireless |
| `0205A2AC` | `NetRace_` | race data over Wi-Fi |
| `0205D0E8` | `Series_` | results of a series of races |
| `0205E548` | `Roster_` | friend roster, results against friends |
| `0211F6B0` | `Wifi_` | the game's side of the Wi-Fi Connection |
| `02142540` | `Wireless_`, `DataShare_` | calls to the wireless driver on the ARM7 |
| `0215109C` | `WifiConfig_`, `WifiUser_`, `FriendKey_` | saved settings, console ID, friend codes |
| ov0 `02185950` | see below | everything needed for the internet |

Overlay 0 is only loaded for Wi-Fi play. Its library part, from the bottom up:

| address | names | what |
|---|---|---|
| ov0 `021A4B64` | `WifiStation_` | joins an access point, sends and receives frames |
| ov0 `021ACEC4` | `TcpIp_` | ARP, IP, ICMP, UDP, TCP, DHCP, DNS |
| ov0 `021A6D28` | `SocketCore_`, `Socket_` | sockets; each has threads of its own |
| ov0 `021A9180` | `Ssl_`, `BigNumber_` and others | secure connections |
| ov0 `02185950` | `NasAuth_`, `Http_`, `NetCheck_` | account server, HTTP, connection test |
| ov0 `021883D4` | `ApConnect_` | finds and joins an access point by itself |
| ov0 `0218A8E4` | `QueryEngine_`, `ServerBrowser_` | list of open games |
| ov0 `0218D540` | `Available_` | asks if online play is still offered |
| ov0 `0218E8D4` | `Presence` | friends, their status, short messages |
| ov0 `0219692C` | `StatsServer_` | stores a small text per player |
| ov0 `02197AD4` | `Transport_` | reliable messages over UDP |
| ov0 `0219A7B0` | `NatPunch_` | opens a path between two home routers |
| ov0 `0219B20C` | `Online_`, `OnlineLogin_`, `OnlineFriends_`, `OnlineMatch_`, `OnlineTransfer_` | the library calls the game uses |
| ov0 `021A39E4` | `ServerReport_` | announces an own open game |

## Local wireless

One console is the parent, up to seven are children. The state is in
`g_localNet`. Before opening a lobby the parent measures how busy each
permitted channel is, seven times, and takes the quietest
(`LocalNet_PickChannel`). The beacon tells the player's name and the number of
players; a console looking for a game keeps up to four parents in its list.

**A local race exchanges only buttons.** Every frame each console shares eight
bytes: its keys, a check value, a mask of players who left and some flags
(`LocalNet_SendFrame`). Everything else is worked out on every console
separately. The random number generator of the race starts from the same number, 0,
on all of them, so item boxes give the same result everywhere (see
[race.md](race.md)). The one for the menus, which draws courses and computer
drivers, starts from the lobby's identification (`LocalNet_OnParentEvent`).

Larger things, such as emblems and ghosts, go through the block transfer. The
parent sends each block once for all who still need it, and one bitmap per
console records what has arrived.

**Groups** are for VS and battles. `RulePage_Init` (`0211B2CC`) has one mode for groups with cards
and one for groups with download players. The second one limits everybody in the group
(`System_IsDownloadGroup`):

| | cards only | with download players |
|---|---|---|
| VS class | chosen | 100cc (`MenuScene_FillRaceSettings`) |
| cups | open if one player has it (`CourseOrder_IsCupOpen`) | Mushroom and Shell Cup (`course_order_cups_guest`) |
| battle courses | all six | `mini_stage1`, `mini_stage4`, `mini_dokan_gc` |

Karts and characters follow the own save, those of the computer drivers the lowest kart level in
the group (`Unlocks_MergeFromPlayers`). Character and kart have to be chosen in 1800 frames
together. Download players are Shy Guy (character 12, kart 36).

## Download play

1. The parent describes the program in its beacons. The description (icon,
   player name, title, text) is too long for one and is cut into pieces.
2. A child asks to join, the parent accepts, and the program follows in
   numbered blocks. The library itself allows 16 programs and 15 children;
   this game uses one and seven.
3. What is sent is the program of the cartridge itself, read back from the
   card (`DownloadFile_ReadProgram`). There is no separate small version.
4. The child restarts, sees that it was booted over wireless
   (`LocalNet_IsDownloadedGame`) and joins the same parent again.
5. From then on the parent's cartridge is the child's file system. Reads are
   sent as requests and answered in pieces (`RemoteFs_ArchiveProc`).

To keep the waiting short, children load archives made for them:
`MenuDL.carc` and `ResultDL.carc` with their language versions, and
`KartModelMainA/B.carc`. The lists are in `DownloadPlay_QueueFirstFiles`
(`020473E4`) and the three functions before it.

## Wi-Fi: getting online

1. `ApConnect_Update` searches all 13 channels for a saved access point,
   Nintendo's USB adapter or one of its public hotspots.
2. A test page is loaded. If a hotspot answers with a login page instead, the
   page is sent to the account server, which replies what to fill in.
3. The game asks if online play is still offered for it. No answer within two
   tries of two seconds counts as yes.
4. The account server gets a form over a secure connection with, among others,
   the game code, console address, language and birthday, and returns a ticket.
5. The ticket opens the connection to the presence server. At the first
   sign-in the console's temporary name is replaced by a permanent one.

### Friend codes

A friend code has twelve digits. It holds the 32-bit profile number and, above
it, a 7-bit check sum over that number and the game code, so a mistyped code or
one of another game is refused without asking a server
(`FriendCode_IsChecksumValid`). The game code used for this is the same in us, eu, jp and kr,
so their codes work with each other. A friendship counts only when both sides have
entered each other's code.

The roster has 60 entries. When it is full, the oldest entry that is not locked
makes room for a new one.

## Wi-Fi: finding players

| kind | who |
|---|---|
| friends | entries of the roster |
| rivals | rating within 1000 of the own one (ratings go from 0 to 10000) |
| regional | same region |
| worldwide | anyone |

There is no central referee. Each console announces itself in a server list and
at the same time asks others to join it (`OnlineMatch_HandleCommand`). The
candidates are rated by the game, a random part mixes equal ones, and a group
that is too small can move over to another host as a whole. Then each pair of
consoles opens a direct connection, up to four players in all.

The set-up before the race (`Wifi_RunSetup`) also runs without a referee:
greeting, player information, character and kart, course vote. A tie in the
vote is broken with a random number whose seed is the sum of clock values from
all players, so everybody gets the same course.

The game looks for four players and is content with two after 60 seconds, or at once if R was held
(`Wifi_RequestMatching`, `WifiMenu_SetQuickMatch`). It plays VS only, 100cc, without teams or
computer drivers (`MenuChoices_FillWifiRace`).

A **series** has four races (`NextRace_SetupWifi`). For each vote there are 1200 frames and 20
courses (`wifi_course_vote_courses`). After the last race each opponent counts as one win or one
loss by the total of points, as neither if they are equal (`Roster_RecordWifiRace`).

The **rating** starts at 5000 and changes after every race, once per opponent
(`NetRace_UpdateRatings`, `net_race_rating_table`): 4 up or down against an equal one, 8 or 0
for a win or loss against one who is more than 1000 better, 0 or 8 against one who is more than
1000 worse, with steps between.

## Wi-Fi: during the race

Unlike a local race, a Wi-Fi race exchanges **positions, not buttons**. Every
second frame a console sends its state, at most 0x68 bytes, to one of the other
three in turn (`NetRace_SendStateToNextPeer`). A packet contains

* a frame counter; older packets than the last one are ignored,
* the progress around the course,
* the items: kind, state and frames left,
* events, mostly the use of items, repeated for a while because packets can be
  lost,
* the state of the kart.

Before the start each console measures the round trip to every other one twelve
times to begin the countdown together.

A console that is silent for 300 frames (600 if it was never heard) is
considered lost, but only removed when all remaining consoles agree
(`NetRace_CheckTimeouts`).

**Leaving early costs losses.** The losses for all races of a series are added
to the player's record at the beginning and taken back at a normal end
(`Roster_CountLossesInAdvance`). They are also taken back if all others vanish.
A player who presses no button for 1800 frames, half a minute, is taken out of
the race (`NetRace_UpdateRacing`).

## Error codes

The number on the screen comes from the step that failed.

| code | step |
|---|---|
| 20000 and above | account server; 20110: the service has ended for this game, 20101: closed for now |
| 23000 and above | HTTP status of the account server (added to 23000) |
| 50000-50099, 51099-51399 | no access point found, or joining it failed |
| 52000-52399 | no address, or the connection test failed |
| 53000-53299 | a public hotspot refused |
| 60000 and above | signing in |
| 70000 and above | keeping the friend list up to date |
| 80000 and above | finding players |
| 90000 and above | connected with other players |

For 50000 to 53299 the last two digits tell which access point was used: 00 to 02 the
saved settings, 03 Nintendo's USB adapter, 04 a public hotspot, 99 none found.
From 60000 on the second digit tells which part of the library failed: 1
presence server, 2 statistics server, 4 announcing an own game, 5 server list, 6 opening
the way to another console, 7 the direct connection between consoles.

## Secure connections

The library speaks SSL 3.0 with RC4 only, checks the server's certificate
against eleven issuers stored in the overlay, and compares the host name. It
has the server side of the protocol as well, which the game never uses.

## Differences between releases

The libraries carry their version as text:

| release | connection library | socket library |
|---|---|---|
| us, eu | 7 October 2005 | 1.0.10200, 6 October 2005 |
| jp | 12 October 2005 | 1.0.10300, 17 October 2005 |
| kr | 1.0.10250, 12 January 2007 | 1.0.10300, 17 October 2005 |

* **jp, kr**: when all others have vanished, the losses counted in advance are
  only taken back if the own connection to the service is still good. In us and
  eu any end of this kind gives them back.
* **jp, kr**: when a downloaded game fails to join the parent, it only repeats the attempt
  to connect (jp `0204DF84`, kr `0204DBC0`). us and eu first look up the parent again in
  the data left by the download (`LocalNet_UseBootParent`).
* **kr**: the statistics server module is gone, and with it the text stored
  with a friend.
* **kr**: the race code notes for each player how many frames behind the
  packets are and how long the longest silence was, and once per frame writes
  them into a status line (kr `0205B748`): `--` for the player, `**` for a lost
  console, `LO` for a negative delay. The line is made on the stack and then
  thrown away, so nothing of it is ever seen.
