# YouTube Dub

Watch YouTube videos in another language and hear them in yours. Click one button on the video, and a new voice replaces the original.

- **Hindi → English** (most other languages work too)
- **Malayalam → Japanese**

It's free. You need a computer with Google Chrome, and about 15 minutes to set it up the first time.

## Set it up on Windows

You only do this part once.

### Step 1: Download it

1. At the top of this page, click the green **Code** button, then **Download ZIP**.
2. Open your **Downloads** folder, right-click the ZIP file and choose **Extract All**. Don't skip this: it won't work from inside the ZIP.
3. Move the extracted folder somewhere it can stay, such as **Documents**. If you move it later, you'll have to do Step 3 below again.

<details>
<summary>Already use Git? Clone it instead</summary>

```
git clone https://github.com/PranavBiju/Translator.git
```

</details>

### Step 2: Start the helper

The helper is a small program that does the translating and makes the voice.

1. Open the folder and double-click **Start Dub Helper (Windows)**.
2. If a blue "Windows protected your PC" box appears, click **More info**, then **Run anyway**.
3. A black window opens and starts downloading what it needs, about 400 MB. This can take several minutes.
4. When it says **Ready!**, it's working. **Leave this window open.** You can minimise it.

### Step 3: Add the button to Chrome

1. In Chrome, type `chrome://extensions` in the address bar and press Enter.
2. Turn on **Developer mode** in the top right corner.
3. Click **Load unpacked** in the top left.
4. Go to the folder from Step 1, click the **extension** folder inside it once, then click **Select Folder**.
5. **YouTube Dub** should now be in the list. To keep its icon handy, click the puzzle piece at the top right of Chrome, then the pin next to **YouTube Dub**.

### Step 4: Get your free Groq key

Groq is the online service that does the translating. A key is like a password that lets the helper use it.

1. Go to [console.groq.com/keys](https://console.groq.com/keys) and sign up. It's free.
2. Click **Create API Key**, give it any name, and create it.
3. Copy the key. It starts with `gsk_`, and Groq only shows it once.
4. Click the **YouTube Dub** icon in Chrome and paste it into **Groq API key**. It saves by itself.

Keep the key to yourself, as you would a password.

## Watch a video

1. Double-click **Start Dub Helper (Windows)** and wait for **Ready!** You need to do this each time you restart your computer.
2. Click the **YouTube Dub** icon and choose **Hindi → English** or **Malayalam → Japanese**.
3. Open a YouTube video. If it was already open before you added the extension, refresh the page.
4. Move your mouse over the video and click **Dub in English** (or **Dub in Japanese**) in its top left corner.

The video pauses for a few seconds while the first part is prepared, then plays with the new voice. The dub stays on for the next video too. Click the button again to turn it off.

You can also change the voice, or bring back some of the original sound, by clicking the **YouTube Dub** icon.

## If something goes wrong

| What you see | What to do |
|---|---|
| No button on the video | Refresh the page, then move your mouse over the video. |
| "The helper isn't running" | Double-click **Start Dub Helper (Windows)** and wait for **Ready!** |
| The dub is stuck and the black window's title starts with "Select" | Click the black window and press **Esc**. Clicking inside it pauses it. |
| "Groq didn't accept the API key" | Copy the key again, or make a new one, and paste it in. |
| "Groq's free limit is used up" | Groq limits how much you can use for free. Try again after the time shown. |
| Malayalam → Japanese is often wrong | That video probably has no automatic Malayalam captions. Try another one. |
| "Couldn't get this video's audio" | Try once more, then try another video. If none work, see **YouTube stopped working** below. |
| The black window mentions a missing DLL | Install [this file from Microsoft](https://aka.ms/vs/17/release/vc_redist.x64.exe), then start the helper again. |
| The download stopped halfway | Close the black window and double-click **Start Dub Helper (Windows)** again. |

Live streams, private videos and age-restricted videos don't work.

Still stuck? Take a screenshot of the black window and send it to whoever shared this with you.

### YouTube stopped working

YouTube changes now and then, which can break the helper until its downloader is updated:

1. Close the black window.
2. Open the **server** folder, click the address bar at the top of the window, type `cmd` and press Enter.
3. Paste this and press Enter: `uv lock --upgrade-package yt-dlp`
4. When it finishes, start the helper again.

## Using a Mac?

The steps are the same, but open **Start Dub Helper (Mac).command** instead. If your Mac blocks it, go to **System Settings → Privacy & Security** and click **Open Anyway**.

## Good to know

- **Privacy:** the video's sound or captions are sent to Groq to be translated. The new voice is made on your own computer. Your Groq key is stored in Chrome on your computer and only sent to Groq.
- **Without a Groq key:** Hindi → English still works, but it's slower, less accurate, and downloads about 500 MB more the first time. Malayalam → Japanese always needs the key.
- **Personal use only:** the helper downloads the sound of the videos you watch, which YouTube's terms don't allow.
