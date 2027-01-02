**STEEL**
**Sean’s Trait & Equipment Editor for Legacy**

**Disclaimer:** This tool was made using my months of research on equipment and player traits in tandem with Claude to fill gaps where my programming knowledge is limited. While I did not write every line of code, I’ve tested every iteration of this editor to ensure that it does not harm your computer or your NHL save files.

**What is this?**
This is an editor for NHL Legacy Edition rosters that looks to bridge one of the gaps between NHL View, EA DB Editor, and the in-game player creation suite. It gives you visibility and control over key player equipment items (stick, skates, gloves, helmet, visor, jersey, and sock tuck), and the ability to change player traits without tedious database editing.

**Requirements:**
- Python 3.10 or newer
- Tkinter: included with Python on Windows and macOS. Linux users can install via sudo apt install python3-tk.
- Pillow: required for stick and skate texture previews. Install via pip install Pillow or the included .bat file.
- eadb.py must be left in the same folder as the script
- Your roster must be extracted from the SYS-DATA and opened in DB format. 

**How does it work?**
When you first launch the tool, it will check if Pillow is installed, and install it for you if it is not present on your machine. If you do not want this process automated, please install it yourself or you will miss functionality. Using the XML information that you would use to open the roster up in EA DB Editor, the program filters out information that isn’t required to make these changes. It only changes the equipment and trait fields.

You can sort by Player ID, name, or team in the left-hand panel. The lists in the right-hand panel are sorted by the in-game equipment ID, and you can search; however, this feature is currently in a somewhat experimental state. When you want to search, type the equipment you want, then click the drop-down arrow. It will show you the options, and then you can select one after closing the menu.

**Equipment**
- The program will read the equipment items from the lists inside the /csv folder. These lists contain all of the visible equipment from the base game, plus hidden items. These can be customized if you have replaced or added equipment to the main game.
- For Sticks and Skates, you can view a preview of the texture you are loading in an on-screen window. I’ve preloaded the skate and stick folder with the RPSGLs from the original game, and you can add custom equipment if you want like I have in my personal installation.
- For Gloves, Helmet, Visor, and Tuck options, there are no previews, but each option is listed in a drop-down menu.

**Traits**
- Traits are stored in 30+ slots, all marked 0 by default. To change or add a trait, simply override its value. Similar to equipment, the list is in the /csv folder, and if more were discovered, they could be added.
- I recommend reading this thread (https://forums.operationsports.com/forums/forum/hockey/ea-sports-nhl/ea-sports-nhl-legacy/631755-player-traits/page2) started by PhatKroger10 over at Operation Sports. Some of the traits are self-explanatory, but they will have a noticeable impact on the gameplay, so it is important to assign them with care.
- O-Zone Risk Taker and D-Zone Risk Taker are experimental as of 5/18/26. They are mentioned in the EBOOT (game’s executable file), but there is not as much evidence as to how they are assigned in the base game.
  
**Support For Other Games**
- NHL 14 and 15 should be supported natively. The equipment list may need to be shortened so you don’t write any null values.
- NHL 12 and 13 may require tinkering to get working. The list of traits and equipment is shorter than 14-LE.
- For games before NHL 12, Traits did not exist yet (they were added in 12), and the same equipment notes apply.

**Future Plans**
I’d love to add in Goalie Pad editing, and possibly Texture Importing so you could seamlessly add new equipment to the game. 

**Acknowledgements**
- Heck You Man’s tools for editing team equipment was a great launching point for this.
- PhatKroger10 and other OperationSports contributors helped map out the traits enough I could fill in the (very few) gaps when I opened the EBOOT in Ghidra.
- DPyro on Operation Sports for sharing an NHL 14 XML to allow mapping and easy editing of these attributes.
Generous open source contributors who made this tool’s dependencies, such as Tkinter and Pillow.
Countless other modders who surely contributed in some way, I just didn’t directly use their work for this.


## New editor (in progress)

An all-in-one editor for players, teams and arenas is being built in the `editor` folder. Players and teams can be edited, and players can change teams. Arenas can be edited too, and have their textures replaced.

- Double-click `Run Editor.bat`, or drag a roster `.db` file onto it. It needs Python 3.10 or newer and nothing else.
- It opens in its own Edge or Chrome window, or in your default browser. Close the black console window to quit.
- Nothing is written until you press Save (Ctrl+S). The first save keeps the original beside it as a `.bak` file.
- The game's menus read a player's type from a copy on each of their teams. The editor keeps those the same, and corrects old ones when it opens a roster, so a roster can have something to save right away.
- The app's name is set in `editor/__init__.py`.
- To run the tests: `python -m unittest`

**Projects.** If you work on more than one mod, save each as a project on the start screen: a name, its roster, its mod folder and, if it has one, its `nhlng.db` with career stats. Click a project to open all of it.
- The Projects button in the toolbar switches while a roster is open, and asks first if there are unsaved changes. With a project open, it shows the project's name.
- All projects share the original game's folder.
- Choosing another mod folder or career stats file while a project is open, or using Save as, changes that project.
- A roster that is in one project opens that project, also when you open it as a file. Other rosters use the mod folder that is set on the start screen.
- Removing a project only takes it off the list. Its files stay.

**Game files.** On the start screen, or with the Game files button once a roster is open, you can point the editor at two exported PS3 or Xbox 360 games: your mod, and the original game. It only reads them, except that textures you import, cards you make, and songs and texts you change go into your mod.
- Player cards, sticks, skates, gloves, helmets, goalie gear and masks are shown from your mod's own files, and from the original where your mod has none. Files can be loose or still in `.big` archives.
- Equipment your mod adds shows up in the lists by its number.
- Goalie pads, blockers, trappers and sticks get their names from `fe/loc/nhl_eng_us.db`, too. Names for the rest are in `csv/goaliepad.csv`, for pads, blockers and trappers, and `csv/goaliestick.csv`. A name there goes before the game's. Gear without one keeps its number, and goalie gear without textures is left out unless a goalie wears it.
- Leagues get the names your mod gives them in `fe/loc/nhl_eng_us.db`.
- The league lists start with the number the game uses, and always have all of the game's leagues, 0 to 14, also those without teams. 15 has the two EASHL teams, or the teams a mod doesn't use. Leagues a mod added, from 16 up, are there if they have a team.
- New files are noticed when you open a roster or reload the window.

**Player cards (PS3).** Drop a photo onto the card on a player's Personal Data tab to make a new one.
- It's processed the way `run.py` in the HeadshotTool folder does it. The large picture in `playerheads` fills its frame, with what doesn't fit cut off evenly and the gradient on top. The small one in `playerheadssmall` shows the whole photo, with white beside it. The sizes are in `editor/cards.py`, and the gradient is `editor/cards/gradient.png`.
- Both `.big` files are written to your mod folder right away. The first time a file is replaced, the old one is kept beside it as a `.bak`. If your mod doesn't have that card yet, it's made from the original game's file, or from another card if there is none.
- A player whose Has a card box is off gets it turned on, and one without a card number gets the first unused one. Those are part of the roster, so save to keep them.
- JPG, PNG, WebP and anything else your browser can show will do.

**Goalie gear in 3D.** The Equipment tab of a goalie shows the pads, blocker, trapper and stick in the goalie's own colors, and the mask in its paint. Drag to turn them.
- It needs the game folders for the textures, and the models in `equipment models/goalie`: `goaliepad_0.rx2`, `goaliestick_0_2.rx2`, and `blocker_0_0.rx2`, `blocker_1_0.rx2`, `trapper_0_0.rx2` and `trapper_1_0.rx2` for the left (0) and right (1) hand.
- Masks are `helmet_0_2.rx2` and cages `cage_0_0_2.rx2` in the same folder, where the first number is the mask style. A style without one there uses the model in the game folders, which is also where neck protectors come from. Style 8 is no mask.
- Each `_tm` file, from `_0_tm` up, says where three of the nine colors go: red, green and blue are the first, second and third. The `_dm` file goes on top. A stick has one `_tm` and three colors.
- Pick a zone, then click one of the team's colors, or any spot in an image you open, drop or paste. The Recolor buttons put the team's colors on a whole piece at once.
- The brand filter goes by the Brand column in `csv`, or the first word of a name from `fe/loc/nhl_eng_us.db`. Gear without a brand only shows under All brands.

**Team data.** The Team Data tab of a team changes its names, arena, colors, league, rivals and the numbers the game uses for its art, audio, tunnel and spotlight.
- The game's menus take the names of teams from the language file, by the art abbreviation. Those are in their own box there. Match to the team name fills them in from the name, city and abbreviation, after showing you what changes.

**Copy from another player.** This helps when a player is in the roster more than once, such as for two seasons, or for a club and a country. Each window lets you tick what to copy.
- Copy whole player, on the Personal Data tab, takes everything: name and bio, appearance, jersey number, ratings, traits, equipment, draft, contract and career stats. Players stay on their own teams, and a contract is only copied between two players who have one.
- Copy appearance, in the Appearance box, takes the head, eye color, skin color, player card and name audio.
- Copy ratings, at the top of the Attributes tab, takes the ratings, potential, player style, fights and biases (habits for goalies), and traits.
- Players with the same name are listed first, with their team, league and overall. The search also takes a team or league.
- Skaters and goalies can't be copied to each other. A player style can't go between forwards and defensemen, unless the position is copied too.

**Copy the look of another team.** The button on the Team Data tab copies logos, jerseys, equipment colors, mask paints and arena art from another team. You tick what to copy, and the window says what each part replaces.
- Files are copied to this team's own numbers in your mod folder, so changing them later leaves the other team as it is. The first time a file is replaced, the old one is kept as a `.bak`.
- If other teams or arenas use the same art ID, this one first gets an unused number, and they stay as they are.
- A jersey keeps its variant number, and replaces this team's jersey with that number unless you choose to keep them all. Numbers of other teams' jerseys, stored jerseys and any other files in your mod are never reused. If a copied jersey was the default Home or Away, it becomes this team's default too.
- The tunnel, spotlight, center line, bounce map, power ring and puck only get the other team's number, so both use the same file.
- Ticking the building also ticks what belongs with it. Each is a line of its own, so it can be copied alone if an earlier copy missed it, and the window says so if your game files don't have it:
  - Crowd data is where the fans sit, in `rendering/crowddata/crowd_[number].cwd` and `.dat`. The game needs both.
  - Enviro is the arena's reflections on helmets, in `rendering/enviro/helmet_[number].rpsgl`. The number in the texture's name inside the file is changed too.
  - Jumbotron is the scoreboard screens, in `rendering/jumbotron/texlib_[number].rpsgl`. The number in the name of every screen inside the file is changed too.
- Ads on the boards are part of the building, so change them afterwards on the arena's Textures tab.
- Files are written right away. The rest is part of the roster, so save to keep it.

**Logo and uniform textures.** Logo textures on the Team Data tab has the logos of the team's art ID, and Textures under each jersey has the uniform's, grouped by the file they're in: menu picture, jersey, name map, pants, socks and helmet logos.
- Import DDS… puts a `.dds` in your mod folder. If your mod has that file, only that texture in it is replaced, and the first time the old file is kept beside it as a `.bak`. If not, your mod gets a copy of the original game's file with the new texture in it. The original game's files are never changed.
- Logos and menu pictures have to keep their size. They can be 32-bit, 24-bit or DXT, and are stored as 32-bit.
- Make all logos from one…, beside the team's logo, takes the finished main logo as a PNG or DDS with transparency and makes the wide, small, calendar, dynasty, reflection and social media ones from it. You choose the color behind the small logo, can zoom in on it up to 400% and move it, see all of them, and untick any you don't want before they're saved. The sizes, places and masks are those of the PSD templates, without their layer effects. They're in `editor/logos.py`, with the pictures in `editor/logos`.
- The other textures can be any size with the same shape, up to 4096, such as 2048 × 2048 for a jersey. They need mipmaps. A `.dds` in another format than the one shown under them is converted when you import it.
- If neither game has a file for a jersey's numbers yet, importing makes one from the closest jersey. The other textures in it are still that jersey's until you import those too.
- Make from textures draws the jersey's menu picture from its color, shine and folds, and puts it in the mod. Make menu pictures… at the top of the tab does it for several jerseys at once. It needs Blender 5.2 or newer and the scene from the Jersey Preview Creator (`NHL_Legacy_Jersey Preview Generator.blend`). The editor looks for that folder inside its own folder and beside it, and asks if it isn't there.
- Copy from another uniform… replaces one of those files with the one from another of the team's uniforms, with every texture in it.
- Beside the textures is the whole uniform on a player in 3D, from the files as they are in the mod folder now, so an imported texture shows right away. Drag to turn it, or look at only the jersey, pants or socks. The name, numbers and captain's letter go where the name map has them, and the folds are drawn too. Shine and helmet logos aren't shown. The models are the game's own, `jersey_0_1_2_0_0_2`, `pant_0_1_0_2` and `playersock_1_2` for the Reebok Edge cut and those with a 0 for Classic, so one of the game folders needs them.
- Edit by dragging… on the name map shows the jersey laid flat, with a box for the name, each number (the front one too), the captain's letter and the Stanley Cup Final patch. Drag a box to move it, or its edges to resize it. Tick or untick each one to turn it on or off, for jerseys without a name or arm numbers. Save to mod folder writes the map with the right codes and clean edges. The lettering comes from the jersey's own font, and is an estimate of the size the game gives it. The codes are in `editor/namemaps.py`.
- PS3 only.

**Crowd textures**, on the Team Data tab, has what the fans wear and hold at the team's home games. They're in `rendering/crowd` and go by the team's art ID.
- `team_[art ID]_0_cm` is clothes, and `team_[art ID]_1_cm` is the same clothes with everyone in a team jersey, which the game uses for some special games. `prop_team_0_[art ID]_cm` is caps, towels and foam fingers, and `prop_team_1_[art ID]_cm` is the hats and scarves of the outdoor arenas (700 to 703).
- Import DDS… and Export work like those of the uniforms. Copy from another team… copies any of the four from another team to this one's number.
- The game only looks for a team's own crowd for art IDs 0 to 29. Every other home team gets the generic one, number 998. This is in the game's program (`EBOOT`), so files with other numbers do nothing in the original game. For those teams the editor says so, and shows the generic textures too.

**Jerseys.** The Jerseys tab has a team's jerseys in the game's order, with the game's own pictures. A jersey is `jersey_[cut]_[art ID]_[variant]` in the game files.
- Add jersey lists every jersey in your game files and roster, starting with the team's own art ID and the ones no team uses. Any other can be added by its numbers.
- If your roster keeps unused jerseys on a custom team, a jersey you add moves from there, and one you remove goes back. Otherwise a removed jersey is deleted from the list. Its art is never touched.

**Equipment colors.** The Equipment tab of a team has the colors of its gloves and helmets, in 3D, and the mask paints its starter and backup get.
- The default is for every jersey. Any jersey can get its own colors instead, which start as a copy of what it had.
- Colors can be for one glove or helmet model only, and players who wear it then keep those when the default changes. The tab lists them, so you can remove them.
- These are the rows of the Stock Team Equipment table: equipment 5 is gloves and 8 helmets. The variant there is the jersey's variant plus one, the era its cut plus one, and the brand the model's number plus one, with 0 for any. That was worked out from the game's own roster.

**Language (LOC).** This tab lists every text in your mod's `fe/loc/nhl_eng_us.db`. Search looks in both names and texts, and texts that differ from the original game's can be shown on their own and put back.
- Save writes it with everything else. The first save keeps your old file as `nhl_eng_us.db.bak`. If your mod has no loose file, it gets one, as a copy of the one the game would use. The original game is never changed.
- Texts can be added, for example for a new art abbreviation or a jersey's own name, `VINTAGE_[cut]_[art ID]_[variant]`. The Jerseys tab has a box for those names too.
- A text can only have characters that are in the file already. That's all but a few, such as ` and ~.

**Music.** This tab lists the 239 songs in `audio/music/music_samples.sbs`: the menus, arenas, goals, organ, anthems and NHL 94 mode. You can listen to them, replace them and put the original's back.
- Choose or drop a WAV, MP3, M4A or FLAC. You can trim it, change its volume or match the original's, and listen before it's converted. An `.sps` that is converted already goes in as it is.
- A song in the menus is in the file three or four times, and those change together. Its title and artist go into `music_musicboxdata.bin`, where the menus get them.
- Songs wait until you save, as the whole file of about 300 MB is written again each time. The first save keeps your mod's old files as `.bak`. If your mod has no songs yet, it gets a copy of the original's with yours in it.
- The converter is in `tools/sx`, and its README says where each file is from. It needs Windows. To listen to songs from the game, the tab offers to download [vgmstream](https://github.com/vgmstream/vgmstream), which goes in the same folder as the editor's settings.
- PS3 and Xbox 360 mods both work, as their songs have the same format. The list of what each song is, `editor/songs.json`, is from Sean's sound tables and is for NHL Legacy. Other games with this format show plain numbers.
- Goal horns, period horns, chants and commentary are in other files, and can't be changed here.
- The code is based on the music page Sean made for the RinkSide launcher, which is under the MIT License, Copyright (c) 2026 RinkSide contributors.

**Numbers and captains.** The Roster tab of a team changes them for that team only. A player can wear another number on another team. A team has one captain, so choosing a new one gives the old one what the new one had: an A or nothing.

**Lines.** The Lines tab of a team has every spot the game keeps: forward lines, pairs and goalies, power plays, penalty kills, overtime, shootout and extra attackers.
- Pick a player in a spot's list, or drag one from the team's players. Dragging one spot onto another swaps the two.
- The game's own teams dress 18 skaters and 2 goalies. Putting a scratched player in a spot dresses them, and whoever loses their last spot sits out if that makes one too many.
- Fill empty spots and Auto lines go by estimated overall and position.

**Strategy.** The Strategy tab of a team has its forecheck, neutral zone, defensive, power play and penalty kill formations, its offensive and defensive pressure, and the style and dials of every forward line and defensive pair.
- The dials go from 0 to 8, and the two pressures from 0 to 4. The dial between the neutral zone trap and the forecheck goes to 7, which is what fits in the file. It's 3 for every team in the original game.
- The names are those of the game's own menus. The values are in the table EeYo, and `editor/strategies.py` has the field of each one.
- The moving rink diagrams are from [Puck's NHL Modding Studio](https://github.com/puckhead73/nhl-modding-studio), made smaller. They're in `editor/web/strategies`, named by the number of the choice.
- A line's Cycle / Shoot dial is 5 for every team in the original game, so it may do less than the others.

**Transactions.** This tab trades players between two teams, releases them to free agency and signs free agents. Check players on either side, and they go to the other.
- Only a player's club changes. National and all-star teams keep them, and aren't in the team lists.
- Whoever moves loses their C or A and their spots in the lines, and the best players who fit take the empty spots of both teams. Someone new sits out if their team has no empty spots, until you put them in the lines.
- If a number is taken, the player gets the nearest free one.
- The original 30 NHL teams get the player's rights and a contract of at least a year. A released player loses their rights and contract, but keeps their last salary.
- Undo last takes back the latest move, lines included, until you open a roster. It can't once lines, numbers or contracts it touched were changed.

**Mask paints** are named for the team whose starter or backup has them in the Teams table. Paints that no team has, or more than three share, are listed as Create-a-player. If both game folders are set, paints only your mod has are listed as Added by your mod.

**Mask textures (PS3).** The Import DDS and Export DDS buttons on a goalie's Equipment tab work on the mask style and paint that are chosen.
- The .dds has to be 512 × 512 with mipmaps. The game's own are DXT1 (BC1), and DXT3, DXT5 and uncompressed ones are converted to that when you import them.
- Importing writes `rendering/goaliehelmet/goaliehelmet_[style]_[paint]_cm.rpsgl` in your mod folder. If your mod has that file, it's replaced, and the first one is kept beside it as a `.bak` file. If not, it's created. The original game is never changed.
- For a paint that doesn't exist yet, choose Other number… in the Mask Paint list first.

**Arena data.** The Arena Data tab of an arena changes every value in its row of the Arenas table except the ID, which teams find it by.
- Beside a number that is for a file, it says which of your game folders has that file. Point at it for the file's name.
- The goal horn, period horn and chant are the numbers in `audio/sfx`, such as `004_goal.abk`. Some numbers in the original game have no file there.
- 999 is the plain power ring and bounce map. The Center Ice Logo is 0 for every arena in the original game.

**Copy from another arena.** The button on the Arena Data tab brings over what another arena has. You tick what to copy.
- The building, crowd data, enviro and jumbotron are copied in your mod folder under this arena's own Arena Art ID, with the names inside the files changed where they have the number. `stadium_[number].rvi` names the light effects of the arena it came from, so it is copied as it is and keeps using those.
- If other arenas have the same Arena Art ID, this one first gets an unused one, and they stay as they are. The first time a file is replaced, the old one is kept as a `.bak`.
- The bounce map, center line, power ring, puck and sounds only get the other arena's number, so both use the same file.
- The name, city, capacity and attendance stay. The center ice logo, banner, tunnel and spotlight go by the home team, and come with Copy the look of another team.

**Arena textures (PS3).** The Textures tab of an arena shows everything drawn on it, with Import and Export for each picture.
- The building and scoreboard screens go by the arena's Art ID, ice from above by its Bounce Map, and the center line by its Center Line. The center logo and championship banner go by the home team's Art ID, and the tunnel and spotlight by the numbers on its Team Data tab. If other arenas or teams use the same file, the tab says so.
- The .dds can have another size than the old one, with sides that are powers of two up to 4096, and all mipmaps. DXT1, DXT3, DXT5 (BC1, BC2 or BC3) and uncompressed ones are converted to the format of the texture they replace.
- Importing changes the file in your mod folder, and the first one is kept beside it as a `.bak` file. If your mod doesn't have the file, it gets a changed copy of the original game's. The original game is never changed.
- `editor/rpsgl.py` reads and changes the files. A building has about 40 textures and its 3D model in one file. The labels come from the names of the model's materials.

**Other Textures.** This tab has every texture file in your mod and the original game, by folder, for what the other tabs don't cover, such as referees, nets, ice spray and menu screens.
- Open folders to get to a file, or search. The search looks in the open folder and everything below it. All files, Your mod and Original game choose what is listed, and the In column says which of the two has a file.
- A file shows every texture in it, with Import and Export. Click a picture to see it larger. Untick Show transparency for textures whose alpha channel is shine.
- Importing changes the file in your mod folder, and the first one is kept beside it as a `.bak` file. If your mod doesn't have the file, it gets a changed copy of the original game's. The original game is never changed.
- `.rpsgl` textures follow the same rules as those of the arenas. Pictures in the menus' `.big` files have to keep their size. Both are converted to the format of the texture they replace.
- Xbox 360 files can be looked at, with only the first picture of an `.rx2`, but not changed. Nor can reflections, such as those in `rendering/enviro`.
- Files of 3D models and menu screens are listed too, and some have no textures.
- Refresh looks for files that were added since. `editor/containers.py` reads and changes the files.

**Power rings (PS3).** The Power Ring tab of an arena makes the animated light boards around the stands. It comes from the Power Ring Maker, and shows each ring as it is now above the new one.
- A ring is seven animations: goal, power play, win, go team, make noise, logo and big logo. Each can have its own text, background, size, colors and one of 19 animations. The name, colors and logo start as those of the home team.
- Save to mod folder writes `powerring_[number]_[0-6].rpsgl` in `rendering/effects`, and beside each the `powerring_lighting` file with the light it throws on the arena. Untick Make a new one to leave one as it is. The first time a file is replaced, the old one is kept as a `.bak`.
- Arenas with the same Power Ring number share a ring. Give this arena its own changes the number to the home team's art ID, or to an unused one if that is taken. The number is part of the roster, so save that too.
- Make for other arenas uses the same text and animations for other arenas, in their own teams' names, colors and logos.
- Import DDS and Export DDS work on one animation: a 256 × 1024 picture with 32 frames of 256 × 32, one below the other. The light is worked out from it.
- The settings are kept in the `power rings` folder beside the editor's own settings, so a ring can be changed later. The preview's speed is a guess.
- The animations under Old scoreboard are for boards without video: words that pop up one by one (LET'S, LET'S GO, LET'S GO BLUES!), one word at a time, or text that sits still and flashes, pulses or switches between two colors. Changes to is the second color. Old scoreboard mix under All animations sets one for each of the seven.
- To add a font, put its `.ttf`, `.otf` or `.woff2` file in a `ring fonts` folder beside `STEEL.py` and open the tab again. It shows up in the Font list by its own name. The fonts are not part of this repository, so check their licenses before you share them. Arena (like the original) stays the closest to the original rings.
- `editor/rings.py` writes the files, and `editor/web/ringart.js` draws them. The fonts in `editor/web/fonts` are under the SIL Open Font License.

**Skater gear in 3D.** The Equipment tab of a skater shows the helmet, gloves, skates and stick.
- The models go in `equipment models/player`: `glove_0.rx2`, `playerskate_2.rx2`, `playerstick_0_2.rx2`, and one for each helmet, such as `helmet_6_2.rx2`. The right-handed stick, the stick tape, the tongues and laces of the skates, the visors and the chin straps come from the game folders.
- Without the models, the tab shows flat pictures instead.
- Gloves and helmets are in the team's default colors. Those are variant 0 in the Stock Team Equipment table, where gloves are equipment 5 and helmets 8. If a team has no variant 0, its lowest one is used. Rows for one brand are only used if a team has no others.

**What it reads from this folder**
- `csv`, `stick` and `skate`: the same lists and textures STEEL uses.
- `audio.txt` and `audiocustom.txt`: the names the announcer can say, for the Name Audio list.
- `createplayer/head/head60000.png` and `createplayer/eyecolor/eyecolor1.png`: pictures exported from the game. Real players' faces go in `createplayer/named player heads` as `head_1082.png`, with names in its `head.txt`. Heads and eyes always come from here, never from the game folders.
- `FHM Season Exports/2025-2026.lg`: season exports from Franchise Hockey Manager, for importing players and careers. `fhm-players.db` holds what was read from them, ready to use, and works without the exports. It's made again by itself when you add or replace a season, as long as the other seasons are there too.

**Career stats** live in the game's `nhlng.db`, not in the roster, so the Career Data tab asks which one to use.

**Import player from FHM**, on the Personal Data tab, brings in a player's bio, draft, attributes and career stats, over a player in the roster or into one of its empty created-player slots as a free agent. Ratings are converted skill by skill, with an FHM 15 as 85 and a 20 as 99 to start with. The **Settings** page changes that. The birth year can be moved so the player is as old in the game's 2015-16 season as in the season the ratings are from.

**Paste from Elite Prospects**, on the Career Data tab, is for players who weren't in the NHL. Open the player's page, copy the stats table with its headings, and paste it. Elite Prospects doesn't let programs read its pages without a licence, so the editor never does: it only opens the site in your browser. Tables from other sites work too if they have a heading row with Season, Team and GP. The game only has the NHL and AHL, so you choose which of the two each league is saved as, or leave it out. College seasons start as NHL. Seasons with several teams become one row.

**Settings**, at the top of the window, has the formula the import uses. You can change what an FHM 15 becomes and what each point above or below it is worth, for all ratings or for one. You can also choose which one or two FHM ratings each is made from, or give everyone the same number. Try it on any player in the FHM data to compare it with the original formula and with that player in the open roster. Each project can have its own formula: change it while the project is open. Projects use the shared one until then, which is what the page changes when no project is open. **Copy a formula** takes over the one of another project. The page also sets what is ticked when an import starts, for all projects. What you change is kept in `settings.json` in `%APPDATA%`, apart from the editor's own files, and the original formula is in `editor/convert.py`.

**Career Stat Update Tool**, at the top of the window, does the NHL career stats of whole leagues or teams at once. It finds each player in the FHM data by name, and by birthday when several share one. Anyone with no match, several, or a doubtful one is listed so you can choose the match yourself. It can also clear their career stats instead, and the Career Data tab does that for one player. Only NHL seasons are brought in from FHM.

**Overalls** are estimated from the ratings (`editor/overall.py`), because the game works them out itself and ignores the stored number.
