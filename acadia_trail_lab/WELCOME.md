# Welcome to Fieldwork, Barnabas

Hi Barnabas,

I made this little Acadia trail app just for you. This page will help you get it running on your Mac. You don’t need to know how Docker or Git works yet; just follow the steps below.

## 1. Get the Fieldwork folder

The easiest way is to ask me to give you a copy of the whole `acadia_trail_lab` folder. Save it somewhere easy to find, such as your Desktop or Documents folder. Keep all the files together inside that folder.

You can skip the Git steps below if you get a folder copy. Git is only one way to download the folder and get updates later.

### Optional: get the folder with Git

1. Open **Terminal**. Press **Command–Space**, type `Terminal`, and press **Return**.
2. Type `git --version` and press **Return**. If macOS asks to install developer command line tools, choose **Install** and wait for it to finish. Then try `git --version` again.
3. Download the project by typing this and pressing **Return**:

   ```bash
   cd ~/Downloads
   git clone https://github.com/sailingpalmtree/projects.git Fieldwork
   ```

   This puts the folder in **Downloads**, with the name **Fieldwork**. If GitHub says you don’t have access, ask me for access or use the folder-copy method above.

   To get newer files later, open Terminal in the **Fieldwork** folder and run `git pull`. Then rebuild the app using the update command in step 4.

## 2. Install Docker Desktop

Docker Desktop is the helper that runs Fieldwork. You don’t need to open or change any Docker settings.

1. Open the [official Docker Desktop for Mac installation page](https://docs.docker.com/desktop/setup/install/mac-install/).
2. On your Mac, open the **Apple menu ** and choose **About This Mac**. Look for **Chip** or **Processor**. On the Docker page, download the version for **Apple silicon** or **Intel** to match.
3. Open the downloaded `Docker.dmg` file. In the window that appears, drag **Docker** into **Applications**.
4. Open **Applications**, then double-click **Docker**. Read the first-run screen and choose **Accept**. If macOS asks for your computer password or permission, ask me to help.
5. Wait for Docker Desktop to finish starting. You’re ready when it says Docker is running.

## 3. Start Fieldwork

1. Open the folder you got in step 1.
2. Double-click **Start Fieldwork.command**. If macOS says it cannot open the file, Control-click it, choose **Open**, then choose **Open** again.
3. The first start needs an internet connection and may take several minutes while the app gets its parts ready. Keep the window open while it starts.
4. When it’s ready, Fieldwork should open in your browser at [http://localhost:8765](http://localhost:8765).

That’s it. For another session, start Docker Desktop first, wait until it is running, then double-click **Start Fieldwork.command** again.

To send me a thought, use **Feedback for Dad** at the top of Fieldwork. It opens an email draft with the page and project details already added. Write your message, add a screenshot in the email app if you want, then press **Send** there.

## 4. A few useful commands

These commands go into **Terminal**, while it is pointed at your Fieldwork folder. To get there, open Terminal, type `cd ` (including the space), drag the **Fieldwork** folder from Finder into the Terminal window, and press **Return**. If your folder has a different name, drag that folder instead.

### Update or rebuild after you get new files

If I give you an updated folder, replace the old folder with it first. If you got Fieldwork with Git, run `git pull` first. Then run:

```bash
docker compose up --build -d
```

This rebuilds and starts Fieldwork. When it finishes, refresh the browser at [http://localhost:8765](http://localhost:8765). If you still see the old page, press **Command–Shift–R**.

### Start, pause, and check Fieldwork

```bash
docker compose up -d
docker compose stop
docker compose ps
```

`up -d` starts or resumes Fieldwork. `stop` pauses it; your saved work stays there. `ps` shows whether its parts are running. You can also double-click **Start Fieldwork.command** to start it.

### Look at messages if something goes wrong

```bash
docker compose logs -f
```

This shows live messages that can help me figure out a problem. Press **Control–C** to stop watching the messages; Fieldwork itself keeps running.

If anything looks confusing or you see an error, show me the message and I’ll help.
