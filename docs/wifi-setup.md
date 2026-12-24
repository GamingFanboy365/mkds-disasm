# Wi-Fi settings program and wireless driver

Two blocks around the wireless hardware that are not part of the game proper:
the settings program in overlay 3 and the driver on the ARM7. Addresses are for
the `us` release. The names are in `annotations/us/wifisetup.txt` and
`wireless7.txt`; `python3 tools/look.py us NAME` shows the code and its note.
What the game itself does with the network is in [network.md](network.md).

## The settings program (overlay 3)

`021B7B60` to `021DA2F0`, almost all Thumb code. It has its own heap, sprites,
text, fades, tasks and sound, all separate from those of the game, but it calls
the operating system and the sound library of the main program directly. No
copies of library code were found in it.

Its files are inside one file, `dwc/utility.bin`, which it mounts as a file
system of its own under the name `dwc`:

| folder | what |
|---|---|
| `char` | pictures and fonts |
| `msg` | one message file per language, with a separate American one |
| `move` | `child.srl`, a small program for the transfer of settings |
| `sound` | a sound archive |

The fifth letter of a picture's name gives the language: `x` for all, `y` for
all but Japanese, otherwise the letter of the language.

The caller gives a language and a number (`WifiSetup_SetOptions`): the lowest
four bits of the number choose the first screen, the bits above are options.

### Screens

There are 34 screens (`SetupScr...`). Each is a chain of steps, and
`g_wifiSetupStep` points to the current one.

| screens | what |
|---|---|
| `Main`, `Options` | first menu; options menu |
| `Slots`, `Method` | connection 1 to 3 or USB connector; how to set it up |
| `Search`, `ApList`, `TextEntry` | search, list of access points, typing the key |
| `Aoss`, `AossDone` | AOSS |
| `SimpleStart`, `...Press`, `...Hold`, `...Done` | Simple Start |
| `Manual`, `AddressEntry`, `Saved` | all settings by hand |
| `AskTest`, `Test`, `TestDone`, `Error` | connection test |
| `Usb`, `UsbWait`, `UsbDone` | Nintendo's USB connector |
| `Info`, `Erase`, `Erased` | MAC address and Wi-Fi ID; erasing everything |
| `Move...` (8 screens) | transfer to another DS |

Erasing everything also makes a new Wi-Fi ID and turns the console off. Closing
the lid cancels the screens that wait for something.

### One-button setup

Two ways are supported, each for the access points of one maker. In both the
user presses a button on the access point.

* **AOSS** (`Aoss_`, `021B7B60`): the console joins a set-up network that the
  access point opens for a short time, and the two exchange encrypted UDP
  messages. The console then stores the best of the networks it was told about.
  The exchange is one long call, so a task in the vertical blank keeps the
  screen alive.
* **Simple Start** (`SimpleStart_`, up to `021C0000`): the console scans twice
  and picks the access point whose network has changed in between. The messages
  are protected with AES and MD5. After 60 seconds it gives up. The menu offers
  it in Japanese only; the code is in every release.

### USB connector

`UsbConnector_Start` looks for access points with the fixed name of Nintendo's
connector and keeps up to 16. The connector says in its beacon if it has
allowed this console. If one has, the settings are done; if others are around
as well, the program asks whether to look for a different one.

### Transfer to another DS

The settings can be moved to another console that has no copy of the game
running:

1. `MoveLink_StartMeasuring` measures the channels and `MoveLink_PickChannel` takes one
   of the quietest at random.
2. `MoveBoot_` sends `child.srl` by download play.
3. `MoveLink_` connects to the started program, and `MoveParent_` sends 0x400
   bytes of settings in pieces of 0x40. The other side answers every piece.
4. When it has succeeded, the settings on this console are erased and it turns
   off. So the settings and the ID exist only once.

`MoveParent_Update` (`021D0EA0`) runs these phases.

### Left over

* `MoveLink_` prints its progress, with the names of all its states, through a
  function pointer (`g_moveLinkPrint`) that is never set.

### A slip when a text goes away

`SetupText_FreeBg` (`021D2148`) clears the tiles of a text layer before giving its
memory back. It tells the two screens apart, takes the size that fits, but asks for the
tiles of the main engine in both cases. So the text of the other engine is not cleared,
and part of the main one is.

### Differences between releases

* **eu, jp**: same code as `us`.
* **kr**: a later version. Korean is language 6, with a font setup of its own,
  and the messages have new, mostly lower numbers. Language 1 is refused
  together with some of the options. Tasks can be paused (their entries grew
  from 0x3C to 0x40 bytes). The display registers are cleared more carefully at
  the start.
* `demo_us` and `demo_eu` have no overlays and so no settings program; `demo_jp`
  has it.

## The wireless driver on the ARM7

`06000000` to `0601A604`. It runs from video memory that the ARM9 lends to the
ARM7. It has three layers and three threads.

| address | names | what |
|---|---|---|
| `06000000` | `WM_` | serves the ARM9: 44 requests (`wm_request_table`), and answers |
| `06001FC0` | `WL_Cmd` | puts a command for the driver into a message and waits for the answer |
| `060086D0` | `WL_` | the driver: the 802.11 protocol and the radio chip |

### The driver

`WL_DriverThreadMain` runs 24 tasks (`wl_task_table`) with four priorities.
Interrupts only do what cannot wait and post a task for the rest.

| address | names | what |
|---|---|---|
| `06008A04` | `WL_TakeTask`, `WL_AllocBlock` and others | tasks, memory, lists of frames |
| `06009B04` | `WL_InitRadio` and others | loads the calibration values from the flash |
| `0600C6E8` | `WL_Irq...` | twelve causes of the wireless interrupt |
| `0600E248` | `WL_...Station...` | table of the known stations |
| `0600F234` | `WL_TaskRunCommands` | runs the commands |
| `0600FBA4` | `WL_TaskScan` and others | commands that take several steps |
| `060104A4` | `WL_Do...` | the command handlers, seven tables |
| `06012EDC` | `WL_Build...` | makes beacons and all management frames |
| `060143CC` | `WL_StartQueue` and others | three send queues |
| `060157B8` | `WL_On...` | reacts to received frames |

At the start the driver tests the memory and the registers of the radio chip
and checks the settings in the flash by CRC. Errors are kept as bits in the
status it returns.

The driver is more complete than the game needs. As a parent it can act as a
real access point: it handles association requests, authentication with a
challenge text, and keeps frames for sleeping stations. There are also two test
modes that send without a break (`WL_DoTest`).

### Local multiplayer

* The parent sends one frame to all children. Each child has a turn to answer
  by hardware, and a closing frame tells who was heard. Children who were not
  heard are asked again.
* Data is packed from four queues by priority (`WM_PackQueuedData`). Each
  packet has a port of 0 to 15. Ports 8 to 15 number their packets and repeat
  them until everyone has them; the others give up after a set number of tries.
* **All consoles draw their pictures at the same moment.** The parent puts the
  start time of its picture into the beacon. Each child compares it with its
  own and sets its line counter back by up to 6 lines per picture until both
  agree (`WM_MeasureVcountError`, `WM_AdjustVcount`).
* The scheduled moment for the frames is line 260 on the parent and line 240 on
  a child, so data is ready before the next picture starts.

### A mistake

`WL_TaskAgeAccessPoints` (`06018504`) should age the four remembered access
points. Its loop never moves on to the next entry, so only the first one gets
older, and four times as fast as meant.

### Versions

All full releases have driver version 2.64.00 with the same code. The `us` and
`eu` demos have 2.39.00, the `jp` demo already has 2.64.00.
