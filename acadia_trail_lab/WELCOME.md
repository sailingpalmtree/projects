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

If anything looks confusing or you see an error, show me the message and I’ll help.
