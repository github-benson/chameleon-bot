import discord
from discord.ext import commands
import logging
from dotenv import load_dotenv
import os
from discord.ui import UserSelect
import random
from supabase import create_client, Client
import re

load_dotenv()

token = os.getenv('DISCORD_TOKEN')

url: str = os.getenv("SUPABASE_URL")
key: str = os.getenv("SUPABASE_KEY")
supabase: Client = create_client(url, key)

handler = logging.FileHandler(filename='discord.log',encoding='utf-8',mode='w')
intents = discord.Intents.default()
# intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix='/',intents=intents)

# for testing
try:
    guild = discord.Object(id=os.getenv('GUILD_ID'))
except:
    guild = None

def parse_txt_file(filename):
    with open(filename, 'r', encoding='utf-8') as f:
        content = f.read()
        words = re.split(r',\s*', content)
        words = [word.strip() for word in words if word.strip()]
        return words

words = []
try:
    words = parse_txt_file("wordlist_private.txt")
except:
    words = parse_txt_file("wordlist_example.txt")

@bot.event
async def on_ready():
    print(f"We are ready to go in, {bot.user.name}")

    try:
        synced = await bot.tree.sync(guild=guild)
        print(f"Synced {len(synced)} commands to guild {guild.id}")
    except Exception as e:
        print(f"Error syncing commands: {e}")

class MyView(discord.ui.View):
    def __init__(self):
        super().__init__()
        self.selected_players = None

    @discord.ui.select(cls=UserSelect, min_values=1, max_values=25, placeholder="Select players")
    async def select_callback(self, interaction, select):
        self.selected_players = select.values
        await interaction.response.defer()

    @discord.ui.button(label="Start with players!", style=discord.ButtonStyle.primary)
    async def button_callback(self, interaction, button):        
        players = self.selected_players
        random.shuffle(players)

        if len(players) < 2:
            await interaction.response.send_message("Please select at least 2 players.", ephemeral=True)

        await interaction.response.defer()
        await interaction.delete_original_response()
        
        all_mentions = ', '.join([member.mention for member in players])     

        await interaction.followup.send(f"""A new game has started!
Order: {all_mentions}""")
        
        word = random.choice(words)

        response = (
            supabase.table("games")
            .insert({"host": interaction.user.id, "word": word})
            .execute()
        )

        gameid = response.data[0]['id']

        chameleon = random.randint(0, len(players)-1)
        for i,user in enumerate(players):
            is_chameleon = False
            if i == chameleon:
                is_chameleon = True
                await user.send(f"""You are the chameleon 🦎
Game status: **ongoing**""")
            else:
                await user.send(f"""The word is: {word}
Game status: **ongoing**""")
            
            try:
                response = (
                    supabase.table("users")
                    .insert({"userid": user.id, "gameid": gameid, "is_chameleon": is_chameleon})
                    .execute()
                )
            except Exception as e:
                print(f"An error occurred: {e}")

@bot.tree.command(name="start", description="Start Chameleon game on Discord.", guild=guild)
async def start_command(interaction: discord.Interaction):
    response = (
        supabase.table("games")
        .select("id, word")
        .eq("host", interaction.user.id)
        .execute()
    )

    if response.data:
        await interaction.response.send_message("You must end your current game before hosting a new one!",ephemeral=True)
        return

    await interaction.response.send_message(view=MyView(),ephemeral=True)

@bot.tree.command(name="end", description="End an existing Chameleon game.", guild=guild)
async def end_command(interaction: discord.Interaction):
    response = (
        supabase.table("games")
        .select("id, word")
        .eq("host", interaction.user.id)
        .execute()
    )

    if not response.data:
        await interaction.response.send_message("You are not currently hosting an ongoing game!",ephemeral=True)
        return

    gameid = response.data[0]['id']
    word = response.data[0]['word']

    response = (
        supabase.table("users")
        .select("userid, is_chameleon")
        .eq("gameid", gameid)
        .execute()
    )
    
    users = []
    chameleon = {}

    try:
        for entry in response.data:
            userid = entry['userid']
            is_chameleon = entry['is_chameleon']

            user = bot.get_user(userid)
            if not user:
                user = await bot.fetch_user(userid)
            if user:
                users.append(user)

                if is_chameleon:
                    chameleon = user
    except Exception as e:
        print({e})

    chameleon_mention = chameleon.mention or "error"
    
    phrase = random.choice(["Turns out","Woah!","Looks like","Haha, fair dinkums!","Would you look at that...","I'm speechless...","Well, well, well...","Huh,","Indeed,"])
    await interaction.response.send_message(f"""Game ended! The word was: {word}
{phrase} {chameleon_mention} was the chameleon! 🦎🦎""")
    
    response = (
        supabase.table("games")
        .delete()
        .eq("id", gameid)
        .execute()
    )

    response = (
        supabase.table("users")
        .delete()
        .eq("gameid", gameid)
        .execute()
    )

    for user in users:
        dm_channel = user.dm_channel
        
        if dm_channel:
            async for message in dm_channel.history(limit=50):
                if message.author == interaction.client.user:
                    new_text = message.content.replace("\nGame status: **ongoing**","\nGame status: **ENDED**")
                    await message.edit(content=new_text)
                    break


bot.run(token, log_handler=handler, log_level=logging.DEBUG)