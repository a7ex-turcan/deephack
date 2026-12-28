# Changelog

What changed in each release of deephack, newest first. The notes of a GitHub release are its section
here: the release workflow takes them from this file, and does not build a version that has no section.
What is on `main` and in no release yet is under "Unreleased", which gets the version's heading when
the release is cut.

"Patch" is the direct drawing patch for the cooler's firmware. The app carries it and installs it from
Settings; a newer one is offered there when the cooler has an older one.

## 0.29.1 (2026-12-28)

- **YouTube refusing a PC without saying so, once more.** Some days YouTube lets the first byte of such a video be read and refuses the rest, so the check of 0.29.0 took the video for one that plays, and a playlist went from video to video with none playing. The video is now asked for the way the player reads it.
- **A cooler that stops answering.** A cooler with the newest firmware patch stood on one picture overnight and answered nothing, and came back after a few harmless questions over USB. deephack now asks those by itself before it calls the cooler silent, and keeps a short log of what happens to the cooler (`device.log` in its settings folder).
- **A cooler whose screen stands still.** The cooler's own firmware once waited for its memory card with no end: the screen stood on one frame, and what deephack sent was taken and never shown. deephack now notices within 20 seconds, restarts the cooler by itself when it finds it in that wait, and says so in the window when the screen stands still for another reason.

## 0.29.0 (2026-12-21)

- **Video: YouTube playlists.** A link to a playlist plays its videos one after the other, from the one the link is to, and round again. **Previous** and **Next** are new buttons (and keys), and the window says which video of how many is on. After a restart it goes on with the video it was at. *A link to a playlist* on the mode's page plays the one video over and over, as before.
- **YouTube refusing a PC without saying so.** YouTube now and then hands a PC it takes for a bot a video that will not open ("403 Forbidden"), where it used to say that it wants a sign-in. With *Sign in with your browser* on, such a video is now asked for with the browser's login as well, and plays. With it off, the window says what is wrong and that signing in may help.

## 0.28.0 (2026-12-15)

- **Now Playing: lyrics.** The line being sung can stand where the title and artist are, with the next one under it, each fading in as it is sung; the title comes back between verses and for tracks without lyrics. They come from LRCLIB, a free collection of lyrics, once per track. It is off unless you turn it on (Now Playing, Lyrics), and needs the direct drawing firmware.
- **Now Playing: the lights pulse to the beat.** While music plays, the pump head's lights take the picture's colours and pulse with the bass of what the PC plays. It is on unless you switch it off (Now Playing, Lights), and needs the cooler's light set to pick up the screen's edges and the direct drawing firmware 16 or newer.

## 0.27.0 (2026-12-14)

- **Video: a video that stops playing no longer looks like a hung screen.** When it will not open again, the cooler says why from the second try on, where the last picture used to stand. The tries come less often, every two minutes at the most. YouTube's check for bots, which can refuse a PC every video for hours, is said in plain words.
- **YouTube links: Sign in with your browser.** When YouTube takes your PC for a bot, deephack can ask again with the YouTube login of your default browser, for an hour at a time. It is off unless you turn it on (Settings, YouTube links). It needs deno or Node, and works with Firefox; Chrome keeps its cookies from other programs.

## 0.26.0 (2026-12-10)

- **Video: the black bars in a video's own picture are cut off.** A film in a wide format has them above
  and below its picture. deephack finds them as the video plays and fills the screen with the picture
  alone, half a second in. Subtitles in them bring them back. *Black bars in the video* on the mode's
  page leaves them. Now Playing's music video loses them too.

## 0.25.0 (2026-12-09)

- **Sensor readings with DeepCool's app 1.2.17.** That version gave its sensor service another address,
  and deephack showed "no sensor service": no temperatures, no fan speeds. It is found under either
  address now. It also lists the GPU's readings for each graphics card; deephack shows the discrete
  card's. Worked out from DeepCool's installer, not yet confirmed on a PC that has 1.2.17.
- **Sports: the NFL's timeouts on the scoreboard.** While an NFL game is on, three small marks stand
  under each team's record, and one goes out with each timeout the team takes. At the half all three
  are back. In overtime there are two, and three in the playoffs: that part is by the league's rules,
  no overtime has been seen on the feed yet.

## 0.24.0 (2026-12-05)

- **YouTube links: ready for the day YouTube wants its JavaScript run.** yt-dlp says the way links
  play today will end, and that it then needs deno or Node 22 next to it. When a link will not open
  the old way, deephack now has yt-dlp use the one your PC has, and **Settings, YouTube links, Get
  deno** fetches deno for it (42 MB, from PyPI) if you want one. Until that day all is as it was.
- **Video: it goes on where it was.** A video no longer starts from its beginning every time deephack
  starts: where it was is written down when the app is closed, and every twenty seconds while it
  plays. The places of the last ten videos are kept, so one you left for another goes on too. A video
  shorter than two minutes, a live stream, and one left in its first or last seconds start anew.
- **Video: a jump is a second quicker.** Ten seconds back or forward, the end of a pause and a video
  that starts again no longer ask YouTube where the video is: the answer is kept for twenty minutes.
- **Sports: ten minutes of highlights after an NBA game, not twenty-five.** For some games the NBA's
  own channel has only "extended" highlights of 25 to 29 minutes now, and the mode played those. The
  ten to thirteen minutes of another verified channel come first; the long ones are played when
  nobody has the game in a quarter of an hour or less.
- **Stored pictures: none that the cooler takes for a command.** About one stored picture in 140 had
  two bytes in a place where the cooler's firmware reads them as the start of a command. The picture
  arrived whole, but the firmware answered, and the app's next command read that answer in place of
  its own. Seen in the emulator only. deephack makes no such picture any more.

## 0.23.1 (2026-12-04)

- **A screen that froze for good.** With the direct drawing firmware, a PC that was held up for two
  seconds in the middle of a frame could leave the cooler taking no pictures and no commands, with one
  frame standing on the screen, until Windows started it anew. deephack no longer sends a frame it comes
  late to.
- **Direct drawing firmware 17**, offered in Settings: the cooler throws away what comes late of a frame
  and goes on, however the PC was held up.
- **"Cooler does not answer."** A cooler that is connected and takes nothing is no longer called "not
  found", with the advice to check the cable. The window says that it does not answer and has a button
  that brings it back: Windows starts the cooler's USB device again, and asks for an administrator's
  rights first. The PC need not be restarted.
- **Video: hundreds of idle threads fewer.** On a PC with many cores a video left the app with hundreds
  of threads that did nothing: 480 on one with 32 cores, from the first seconds of the video until the
  app was closed. They are not made any more. The picture is the same.
- **Highlights and music videos: found at the first look more often.** One answer in ten of YouTube's
  search comes without the videos' channels, and nothing could be picked from such an answer: the Sports
  mode then said there were no highlights yet and looked again ten minutes later. It is asked again at
  once now, three times at most.

## 0.23.0 (2026-12-01)

- **Sports: a second team.** Pick one beside your first, of any league: a football club and an NBA team,
  say. The list shows each one's last game and its next, either one's game takes over the screen, and
  Auto counts both. When both play at once, the game that began first has the screen, with the other's
  score in a line under it. Each one's last game has its highlights.
- **Sports: highlights after a football match.** From the league's own YouTube channel or one of the two
  clubs' own, and only a video put up when the match was played, so last season's game is not taken for
  this one's. Tried on 80 matches: every one found in five leagues, about half of the European cups',
  few in the Eredivisie, and none of another match. Cup ties and European nights too.

## 0.22.1 (2026-12-01)

- **Firmware: a stronger warning before an install.** On another owner's MYSTIQUE 360 ARGB (firmware
  2.71) the install left the screen dark and the cooler off USB, with DeepCool's own 2.70 too. It came
  back once its owner opened it and renamed the update file on the memory card inside. The app says so
  before an install, and what to try if a cooler stays dark. Reported by rocketman2654 (#79).

## 0.22.0 (2026-12-01)

- **Sports: highlights after an NHL or an NFL game too.** What the NBA had: with the setting on, your
  team's finished game plays its highlights once, from the league's own YouTube channel. Tried on 51 NHL
  and 29 NFL games: every one found, none of another game. The NFL's are told by their season and week,
  its playoffs by their round.
- **Sports: an NFL game shows its down and distance.** Under the score stands where the next play begins
  ("2nd & 8 at CAR 30", in red inside the 20), with a small ball beside the team that has it. It is as
  new as the feed, which changes once a play; after a score there is none until the kick-off.

## 0.21.0 (2026-12-01)

- **Weather and Scene: no more "certificate has expired" on some PCs.** An old Let's Encrypt certificate
  left in Windows' store stopped the forecast there. All of the app's requests now trust Mozilla's list
  of certificates next to Windows' own, so an antivirus or a proxy that reads HTTPS keeps working.
  Found and fixed by MastahKillah.
- **Sports: the NBA mode knows more leagues.** The NFL, the NHL, the WNBA and ten of football's, from the
  Premier League to the Champions League. Pick a league, then a team or all of them; a club's page has
  its cup ties and European nights too. The live scoreboard follows each; football shows its goals with
  minute and scorer. The mode is called Sports now, and what you had picked stays.
- **NBA: the points per quarter add up to the live score.** ESPN's feed changes the score and the points
  per quarter a few seconds apart, and for that long after a basket the table under the score disagreed
  with it. The newer of the two now counts for both, so some baskets also show a few seconds sooner.

## 0.20.1 (2026-11-29)

- **NBA: the scoreboard follows the game.** With the direct drawing firmware your team's game is asked
  for every five to ten seconds instead of every few minutes. The score and the points per quarter change
  as they happen, the game clock runs, a basket lights up in its team's colour (on the pump head's lights
  too), and the final score stays for ten minutes.
- **Ticker and GitHub are live from the start.** In 0.20.0 each took its first look as seldom as on
  DeepCool's firmware (half an hour, unless set otherwise) after every start of the app, and went live
  only then.
- **Ticker has its icon in the list of modes again.** 0.20.0 lost it.

## 0.20.0 (2026-11-29)

- **Ticker: live prices, and up to twenty symbols.** With the direct drawing firmware the prices are
  asked for every minute while a market is open, and one that changed lights up green or red. Twenty
  symbols instead of five, five to a page: the pages turn by themselves, or with Next on DeepCool's own
  firmware. All symbols now come in one request to Yahoo.
- **GitHub: a build is followed as it runs.** With the direct drawing firmware the repository is looked
  at every minute, and every twenty seconds during a build of its default branch. The card shows the
  time the build has taken, counting, and each job as it finishes, then green or red at the end, and
  the pump head's lights with it. Times read "2 hours ago" there.

## 0.19.3 (2026-11-28)

- **Scene and Claude Pet each at their own pace on DeepCool's firmware.** The cooler plays an animation
  at the pace of the first one stored in its place, so whichever of the two came second ran a sixth too
  fast or a fifth too slow. Each has its own place now. The one an older deephack stored stays on the
  cooler; the README says how to remove it. The direct drawing firmware stores none.
- **An animation whose first upload broke off is stored at the next try.** The cooler did not take it
  again until it had been switched off and on. deephack now sends it in a way the cooler takes.

## 0.19.2 (2026-11-28)

- **An upload that breaks off no longer takes the next one with it.** When a picture or an animation
  stopped on its way to the cooler, the cooler went on waiting for the rest and took the next upload for
  it, which was lost. deephack now tells it that the upload is over. By MastahKillah.
- **Memory of video scalers is freed more surely.** The clean-up added in 0.18.0 could be skipped when
  Python happened to be tidying up at the same moment, and then waited for the next video of a new size.
  It is asked for again now until it has run.

## 0.19.1 (2026-11-27)

- **Sensor readings with DeepCool's app 1.2.16.** That version hands the readings out in another shape,
  and deephack found none in it: Live, System and Game Cover's temperatures were all nought. Both shapes
  are read now. Found and fixed by MastahKillah, the project's first contribution from outside.
- **Claude Code's plan limits without a plugin.** One line as Claude Code's status line saves what Claude
  Code tells it, and deephack reads the limits from that: the README has the line, also for in front of
  a status line you have. The claude-hud plugin's snapshot is still read.

## 0.19.0 (2026-11-27)

- **deephack updates itself.** It asks GitHub once a day whether there is a newer release and says so in
  Settings, with what is new, and once in the tray. **Install** there fetches it, checks it and puts it in
  this one's place, settings untouched. A version that does not start leaves the old one running.
- **Only when you say so.** Nothing is fetched before the button is pressed, and "Look for new versions"
  switches the daily look off. A deephack that runs from source is told, and updated as it was installed.
- **A newer firmware patch is said in the tray**, once, when the app carries one the cooler does not have.
  It was a dot on the Settings button only. Installing it is still a button in Settings, and yours to press.
- **Coming from 0.18.0 or older:** those cannot update themselves, so this version is one more download by
  hand: quit deephack and put the new folder in the old one's place. Your settings are kept. From here on
  the app does it.

## 0.18.0 (2026-11-27)

- **Game Cover: temperatures while you play.** With the direct drawing firmware a strip along the bottom of
  the cover shows the CPU's and the GPU's temperature and load, new every second, for as long as the game
  runs. A setting leaves the cover alone. On DeepCool's own firmware the mode is as it was.
- **Game Cover: the lights as two temperature meters** (firmware 16): the CPU's up the left side, the GPU's
  up the right, blue through green and yellow to red, and a side that pulses red when it is hot. Or the
  cover's colours, as before: a setting.
- **Auto** hands on the lights of the mode that has the screen. Until now the Claude Code page's fire and a
  game's team colours were only shown with that mode picked itself, not when Auto showed it.
- **TikTok and Now Playing no longer take more memory by the hour.** What scales a video of a new size, and
  what listens for the place in a music video, was dropped but not freed: 22 MB an hour with TikTok, a
  megabyte with every silence while a music video was looked for. It is freed within seconds now.

## 0.17.0 (2026-11-26)

- **The lights as a mode's own.** With the direct drawing firmware 16 a mode can say what the 14 lights on
  the pump head show, in place of the colours of its picture's edge. The window's preview shows them too.
- **Visualizer:** the lights are two level meters in the look's colours, the left side's for the low notes
  and the right side's for the high ones, as the spectrum has them.
- **Claude Code:** a fire up both sides while a session works, higher the more tokens a minute burn, each
  light flickering; and amber that breathes while a session waits for you.
- **NBA:** while your team's game is on, each side in the colour of the team whose score stands on it, and
  the side that is behind dimmer.

## 0.16.0 (2026-11-26)

- **Claude Code: a live page.** With the direct drawing firmware the numbers no longer wait for a refresh:
  today's tokens and requests are shown in full and count up as requests are logged, and the limit bars
  move when the limits do. On DeepCool's own firmware the mode is as it was.
- **What burns.** A flame and a number for the tokens a minute that the last sixty seconds took, all
  sessions together, with the output tokens among them and the last half hour as a small graph. The flame
  has five sizes, the largest from three million tokens a minute, and goes out when nothing is asked.
- **Who is at it.** A line for each session that is working, with its name and how long it has been busy,
  and one in amber for each that waits for you, with what it waits for. Claude Code's own record of its
  sessions says which they are, so a session that thinks for minutes without writing anything still counts.
- Measured on the cooler: eight pictures a second while a session works, 7 % of a processor core for the
  whole app. When no session works the page stands still.
- **The cooler's light, picked by deephack.** DeepCool's firmware gives each of the 14 lights on the pump
  head the colour of one pixel near the screen's edge, and jumps from one colour to the next. With the
  direct drawing firmware 16, each light gets a share of the whole edge of the picture and fades to it.
- **What a light sees.** A coloured shape counts for more than the dark page or the white text around
  it, and a dark picture still glows. A new setting, Light brightness, dims the light. Stored pictures
  and older firmware are as before.
- **Direct drawing firmware 16**, offered in Settings: a command for the lights' colours, and the fade,
  sixty steps a second, done on the cooler.
- **The lights in the window.** The preview of the screen has the glow of the 14 lights beside it, as the
  cooler shows them for that picture: with their fade where deephack picks the colours, and the cooler's
  own one pixel a light where it picks them itself. No cooler is needed to see it.

## 0.15.0 (2026-11-25)

- **Photo Frame: "Fill and move across".** A new choice under Fit. A photo that is wider or taller than
  the screen fills it and moves slowly from one side to the other while it is up, every other photo the
  other way. It needs the direct drawing firmware; without it the photo fills the screen and stands.
- How often the cooler gets a picture goes by how fast the photo moves: 27 a second for a photo that is
  up 15 seconds, 5 a second for one that is up 5 minutes, one every two or three seconds for an hour.
- **Photo Frame: Next and Previous.** Two buttons on the mode's page, and two keys that work whatever
  window is in front (Ctrl+Alt+PgDown and Ctrl+Alt+PgUp unless you set others). Previous goes back
  through the photos that were up, also after deephack was started again, and Next comes forward the
  same way before it picks new ones.
- **Photo Frame: a photo changes when its time is up.** The next photo is loaded a few seconds ahead.
  On the cooler the change began 350 to 480 ms after its time before, and begins within 6 ms of it now:
  a photo that moves across no longer stands at the end of its way.
- **Video: Pause, and ten seconds back or forward.** Buttons on the mode's page, and keys for them if
  you set some there. Pause holds picture and sound; a jump takes a second or two for a link, as the
  video is opened anew at the other place. TikTok gets Pause as well.
- **Ticker: Next.** A button, and a key (Ctrl+Alt+PgDown unless you set another): one symbol at a time,
  large and with its chart, and after the last one the list again.
- **Keys that belong to no mode.** Settings has a new section, Keys: one for the next mode, one for the
  previous mode, and one that switches drawing on the cooler off and on. None is set until you set it.
  They work whatever window is in front and whatever mode is on the cooler.
- When two settings ask for the same key, the page says which of them has it. The keys in Settings come
  before a mode's own.
- **Now Playing: music videos that are longer than the track.** Most are: a scene before the song, a
  pause in it, credits after it. Such a video plays now too, from where the song is: deephack finds
  that place by the video's sound. It appears once the place is known, some sixteen to eighteen seconds
  into the track; until then the cover shows, and the mode's line says that it is listening.
- Of fifty well-known tracks, 16 had a video that could be played before. In a trial of the 37 that
  have a video on the artist's channel, with an upload of the track standing in for the player, 29 were
  followed through half the track or more; where a second way of looking knew the place, this one had
  it right for 5,566 of 5,742 seconds.
- A video whose song is another recording (a live cut, another mix) is not shown: played against
  another track's video, 4,479 looks believed nothing.
- **Videos of the track's own length are put right too.** They turned out to be half a second to two
  seconds off, and two of them a third of a percent slower than their track. They still play at once,
  and move to their place when it has been heard.
- **What it listens to:** the PC's sound output, as the Visualizer does (Windows hands a program a copy
  of it; no microphone), while a track with a video plays and the Music video setting is on. It is
  compared on the PC and not kept. The video's sound is read from YouTube once when the track starts:
  three to six seconds.

## 0.14.0 (2026-11-24)

- **Photo Frame: one photo fades into the next.** With the direct drawing firmware a change is a
  crossfade of one second, 27 pictures a second on the cooler. "A cut" in the mode's settings switches
  it off.
- **Photo Frame: a new photo as often as every 15 seconds** with the direct drawing firmware, where
  nothing is written to the cooler's flash. On DeepCool's own firmware the shortest stays 15 minutes.

## 0.13.1 (2026-11-24)

- **A firmware update is sent only when the cooler has room for it.** The app asks the cooler first (a
  patch from 4 on can be asked). One without room is sent nothing, and the app says so within a second.
  Before, the file was sent whole and the cooler threw it away without a word.
- **An update that found no room waits for the cooler's next start.** A patch before 15 keeps 384 KB
  from the first picture it draws until the cooler loses power. The app remembers the update and sends
  it by itself the next time it starts on a cooler that has just been switched on, before it draws
  anything. Settings shows that it is waiting, and has a button to call it off.
- Before an update from a patch older than 15, the app puts its own plain picture on the cooler's
  screen: with a large stored picture on show the cooler was short of room by 36 KB.

## 0.13.0 (2026-11-24)

- **Firmware patch 15: a new picture at every refresh of the panel.** The cooler's panel refreshes 55
  times a second, and a drawn frame took two refreshes: 27 pictures a second at the most. The patch
  leaves out a copy the cooler made of every frame, and has it redraw at once. 55 pictures a second
  reach the glass.
- **Smooth video.** A video of 30 pictures a second is shown 30 times a second (it was 27), and the NBA
  highlights play at 30. The Visualizer runs at 41 pictures a second.
- **Updates and uploads that were dropped without a word.** The cooler needs 2 MiB of its memory in one
  piece for an upload. With patches 3 to 14 holding their frame buffers there could be 36 KB too little:
  a firmware update was sent whole and the cooler went on as before, unchanged and unharmed. Patch 15
  gives its buffers back before an upload.
- Updating *to* patch 15 from an older patch can still be dropped that way, and the app says so when it
  is. The cooler has the most room right after the PC was switched on, before anything was drawn.
- The patch can be told to write a word of the cooler's memory (patch 10), for trying a setting on the
  running firmware.
- Patches 10 to 14 were steps on the way and are in no release.

## 0.12.0 (2026-11-24)

- **Firmware patch 9: frames arrive faster.** The cooler takes a frame's bytes at 997 KB a second,
  whatever the frame's size. Patches 3 to 6 took frames over 26 KB at 540: a frame of 40 KB every 100 ms,
  now every 55. A frame of up to 33 KB is on the glass at the panel's next refresh (it was 26 KB).
- **Sharper video at the same rate.** With patch 9 on the cooler, Video and TikTok let a frame be 32 KB
  where they kept it to 22, and go up to JPEG quality 80 where they stopped at 65. The NBA highlights
  play at quality 65 and more, 27 pictures a second.
- Patches 7 and 8 were tries on the way and are in no release.

## 0.11.1 (2026-11-24)

- **Smaller frames.** Every drawn picture carries Huffman tables made for it. The cooler shows the same
  pixels from fewer bytes: 3 to 5 % fewer for a busy picture, 25 to 45 % for a page with flat areas, 61 %
  for a screen of one colour.
- `tools/screen.py`: the cooler's screen read back over USB, pixel for pixel (needs patch 4 or later).

## 0.11.0 (2026-11-23)

- **Firmware patch 6: deephack's own start screen.** While the PC starts, the cooler shows deephack's
  logo where DeepCool's was, from the first moment until an app takes the screen over.
- The patch can be asked for the cooler's memory (patch 4). `tools/fw/dump.py` reads the bootloader out
  with it.

## 0.10.0 (2026-11-23)

- **Firmware patch 3: a part of the picture drawn by itself.** When only one rectangle of a picture
  changes, the page is sent once and after that only the rectangle. The NBA highlights use it: 21 KB a
  frame where the whole page was 29.
- For modes: return `Part(page, picture, at)`. A cooler with an older patch gets whole pictures.

## 0.9.0 (2026-11-23)

- **NBA: the highlights of your team's game**, once it is over: found on YouTube, played once between
  the final score and the points per quarter, with a button and a key to play them again. Off unless
  switched on.
- **Now Playing: the track's music video**, in step with the music, in the cover's place or over the
  whole screen. Off unless switched on.
- Scene: Chișinău's City Gates are wider.

## 0.8.0 (2026-11-23)

- **More pictures a second.** The cooler had been waiting for the app, not the other way round. A
  YouTube video of 25 a second gets 25 (16 before), TikTok 24 to 27, the dancing pet and the Visualizer
  26, Mirror 19 to 26. Video and TikTok lower the JPEG quality before they drop pictures.

## 0.7.1 (2026-11-23)

- Fixed: Video kept some thirty idle threads for every size of video it had played (#53).

## 0.7.0 (2026-11-23)

- Claude Pet: the title and artist of the song it dances to, above it, and the album's cover behind the
  dance (which can be switched off).

## 0.6.0 (2026-11-23)

- **Mirror**: a window or a part of the screen on the cooler, live.
- **Scene: real cities**, drawn by their landmarks: Chișinău, Paris, London, New York, Tokyo.
- Countdown: a Christmas look.
- Settings: a newer yt-dlp can be fetched from the app, for when YouTube links stop working.
- `tools/longrun.py`, for runs of hours on the cooler, and `docs/reversing.md`, how the cooler's screen
  was reverse engineered.

## 0.5.0 (2026-11-22)

- **A Settings page**: what belongs to the app, the cooler and its firmware is there now, off the mode
  pages.
- Video and TikTok: sound from the PC, in time with the picture.
- The MIT licence, and a list of what the standalone app carries.

## 0.4.0 (2026-11-20)

- **TikTok**: random videos without an account, with Next and Previous as buttons and as keys.

## 0.3.0 (2026-11-20)

- **Video**: a YouTube link or a video file plays on the cooler. Needs the direct drawing firmware.

## 0.2.0 (2026-11-20)

- **The app installs the direct drawing firmware** on the cooler, and DeepCool's own again, from its
  window.
- Firmware patch 2: frames are taken after a fast animation has played, and the patch says which version
  it is.

## 0.1.0 (2026-11-20)

The first release.

- Modes: Now Playing, Weather, Claude Code usage, Claude Pet, NBA, Countdown, Photo Frame, Game Cover,
  Ticker, System, Live (the cooler's own sensor screens), GitHub, Calendar, Scene, Visualizer, and Auto,
  which shows whatever has something to show.
- **Direct drawing**: a patch for the cooler's firmware that shows a picture straight from USB, without
  storing it. With it every mode is drawn live: a progress bar in Now Playing, a city with moving cars,
  a pet that dances to the beat.
- The cooler's side light and, through OpenRGB, the PC's other lights follow the screen.
- An emulator that runs the cooler's firmware (`tools/emu`), which is where the patch was written.
- Releases built by GitHub: the standalone app, the wheel and the source archive.
