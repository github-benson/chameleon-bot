import discord
from discord import app_commands
from discord.ext import commands
import logging
from dotenv import load_dotenv
import os
from discord.ui import UserSelect
import random
from supabase import create_client, Client
import re
from datetime import timedelta

load_dotenv()

token = os.getenv('DISCORD_TOKEN')

url: str = os.getenv("SUPABASE_URL")
key: str = os.getenv("SUPABASE_KEY")
supabase: Client = create_client(url, key)

handler = logging.FileHandler(filename='discord.log',encoding='utf-8',mode='w')
intents = discord.Intents.default()
intents.message_content = True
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
    def __init__(self, chameleon_count, minimum=int, maximum=int):
        super().__init__()
        self.selected_players = None
        self.chameleon_count = chameleon_count
        self.minimum = minimum
        self.maximum = maximum

    @discord.ui.select(cls=UserSelect, min_values=1, max_values=25, placeholder="Select players")
    async def select_callback(self, interaction, select):
        self.selected_players = select.values
        await interaction.response.defer()

    @discord.ui.button(label="Start the game!", style=discord.ButtonStyle.primary)
    async def start_callback(self, interaction, button):        
        players = self.selected_players
        random.shuffle(players)

        if len(players) < 3:
            await interaction.response.send_message("Please select at least 3 players.", ephemeral=True)
            return
        
        if self.chameleon_count:
            mystery = False
            count = self.chameleon_count
            if self.chameleon_count > len(players) - self.chameleon_count:
                await interaction.response.send_message("You can't have more chameleons than non-chameleons.", ephemeral=True)
                return
        else:
            mystery = True
            count = random.randint(self.minimum,self.maximum)
            if self.maximum > len(players) - self.maximum:
                await interaction.response.send_message("You can't have more chameleons than non-chameleons.", ephemeral=True)
                return 
        
        for user in players:
            if user.bot:
                await interaction.response.send_message("Do not include bots in selected players.", ephemeral=True)
                return

        await interaction.response.defer()
        await interaction.delete_original_response()
        
        all_mentions = ', '.join([member.mention for member in players])     

        invalids = []
        for user in players:
            try:
                await user.create_dm()
            except discord.Forbidden:
                invalids.append(user.display_name)

            thisvalid = False
            for guild in bot.guilds:
                if guild.get_member(user.id) is not None:
                    thisvalid = True
            if not thisvalid:
                invalids.append(user.display_name)
        
        if len(invalids) > 0:
            if len(invalids) == 2:
                result = invalids[0] + " and " + invalids[1]
            elif len(invalids) > 1:
                result = ", ".join(invalids[:-1]) + ", and " + invalids[-1]
            else:
                result = invalids[0]
            
            await interaction.followup.send(f"{result} cannot be dm'd by the bot (The bot does not share guilds with them, or the user's dms are closed).",ephemeral=True)
            return
        
        if mystery:
            await interaction.followup.send(f"""{interaction.user.display_name} has started a *👻 mystery game 👻* with {self.minimum} to {self.maximum} chameleons
Order: {all_mentions}""")
        else:
            if count > 1:
                thing = "chameleons"
            else:
                thing = "chameleon"
            
            await interaction.followup.send(f"""{interaction.user.display_name} has started a new game with {count} {thing}
Order: {all_mentions}""")
            
        word = random.choice(words)

        response = (
            supabase.table("games")
            .insert({"host": interaction.user.id, "word": word})
            .execute()
        )

        gameid = response.data[0]['id']

        chameleon = random.sample(players, count)
        
        for user in players:
            is_chameleon = (user in chameleon)
            if is_chameleon:
                if count > 1 or mystery:
                    prefix = "a"
                else:
                    prefix = "the"
                await user.send(f"""__**{interaction.user.display_name}'s game**__
You are {prefix} chameleon 🦎
Game status: **ongoing**""")
            else:
                await user.send(f"""__**{interaction.user.display_name}'s game**__
The word is: {word}
Game status: **ongoing**""")
            
            try:
                response = (
                    supabase.table("users")
                    .insert({"userid": user.id, "gameid": gameid, "is_chameleon": is_chameleon})
                    .execute()
                )
            except Exception as e:
                print(f"An error occurred: {e}")
    
    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.danger)
    async def cancel_callback(self, interaction, button):
        await interaction.response.defer()
        await interaction.delete_original_response()

# @app_commands.guilds(discord.Object(id=guild.id))
@app_commands.allowed_installs(users=True)
@app_commands.allowed_contexts(private_channels=True)
class StartGroup(app_commands.Group, name="start"):
    @app_commands.command(name="game", description="Start Chameleon game on Discord.")
    @app_commands.describe(chameleon_count="Number of chameleons in the game (1-5)")
    async def startgame_command(self, interaction: discord.Interaction, chameleon_count: int = 1):
        if chameleon_count > 5:
            await interaction.response.send_message("Woah there! That's too many cold-blooded reptiles!",ephemeral=True)
            return
        
        if chameleon_count <= 0:
            await interaction.response.send_message(f"What? You can't have... {chameleon_count} chameleons...?",ephemeral=True)
            return

        response = (
            supabase.table("games")
            .select("id")
            .eq("host", interaction.user.id)
            .execute()
        )

        if response.data:
            await interaction.response.send_message("You must end your current game before hosting a new one!",ephemeral=True)
            return

        await interaction.response.send_message(f"Selecting players for a {chameleon_count}-chameleon game...",view=MyView(chameleon_count=chameleon_count),ephemeral=True)

    @app_commands.command(name="mystery-game", description="Start a game with a mystery number of chameleons.")
    @app_commands.describe(minimum="Minimum number of chameleons")
    @app_commands.describe(maximum="Maximum number of chameleons")
    async def startmysterygame_command(self, interaction: discord.Interaction, minimum: int, maximum: int):
        if maximum <= minimum:
            await interaction.response.send_message("Minimum must be lower than the maximum.",ephemeral=True)
            return
        
        if maximum > 5:
            await interaction.response.send_message("Maximum must be lower than 5.",ephemeral=True)
            return

        if minimum <= 0 or maximum <= 0:
            await interaction.response.send_message("You can't do that.",ephemeral=True)
            return

        response = (
            supabase.table("games")
            .select("id")
            .eq("host", interaction.user.id)
            .execute()
        )

        if response.data:
            await interaction.response.send_message("You must end your current game before hosting a new one!",ephemeral=True)
            return

        await interaction.response.send_message(f"Selecting players for chameleon game... ({minimum} to {maximum} chameleons)",view=MyView(chameleon_count=None,minimum=minimum,maximum=maximum),ephemeral=True)

# @app_commands.guilds(discord.Object(id=guild.id))
@app_commands.allowed_installs(users=True)
@app_commands.allowed_contexts(private_channels=True)
class EndGroup(app_commands.Group, name="end"):
    @app_commands.command(name="game", description="End an existing Chameleon game.")
    async def end_command(self, interaction: discord.Interaction):
        response = (
            supabase.table("games")
            .select("id, word, poll_id")
            .eq("host", interaction.user.id)
            .execute()
        )

        if not response.data:
            await interaction.response.send_message("You are not currently hosting an ongoing game!",ephemeral=True)
            return
        
        await interaction.response.defer()

        gameid = response.data[0]['id']
        word = response.data[0]['word']
        poll_id = response.data[0]['poll_id']

        response = (
            supabase.table("users")
            .select("userid, is_chameleon")
            .eq("gameid", gameid)
            .execute()
        )
        
        users = []
        chameleon_mentions = []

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
                        chameleon_mentions.append(user.mention)
        except Exception as e:
            print({e})

        if len(chameleon_mentions) == 2:
            result = chameleon_mentions[0] + " and " + chameleon_mentions[1] + " were the chameleons!"
        elif len(chameleon_mentions) > 1:
            result = ", ".join(chameleon_mentions[:-1]) + ", and " + chameleon_mentions[-1] + " were the chameleons!"
        else:
            result = chameleon_mentions[0] + " was the chameleon!"

        phrase = random.choice(["Turns out","Woah!","Looks like","Haha, fair dinkums!","Would you look at that...","I'm speechless...","Well, well, well...","Huh,","Indeed,"])
        await interaction.followup.send(f"""Game ended! The word was: {word}
{phrase} {result} 🦎🦎""")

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
        
        if poll_id:
            message = await interaction.channel.fetch_message(int(poll_id))

            if not message.poll:            
                return
            
            await message.end_poll()

# @app_commands.guilds(discord.Object(id=guild.id))
@app_commands.allowed_installs(users=True)
@app_commands.allowed_contexts(private_channels=True)
class PollGroup(app_commands.Group, name="poll"):
    @app_commands.command(name="create", description="Create a poll to vote out the chameleon.")
    @app_commands.describe(hours="Duration voting poll is open")
    async def pollcreate_command(self, interaction: discord.Interaction, hours: int = 24):
        if hours <= 0:
            await interaction.response.send_message("Duration must be at least 1 hour.",ephemeral=True)
            return
        
        if hours > 168:
            await interaction.response.send_message("Duration must be lower than 168 hours (1 week).",ephemeral=True)
            return
        
        response = (
            supabase.table("games")
            .select("id, poll_id")
            .eq("host", interaction.user.id)
            .execute()
        )

        if not response.data:
            await interaction.response.send_message("You can't create a poll if you're not hosting a game!",ephemeral=True)
            return
        
        gameid = response.data[0]['id']
        poll_id = response.data[0]['poll_id']

        if poll_id:
            await interaction.response.send_message("You already created a poll for this game. Use /poll close before creating a new poll.",ephemeral=True)
            return
        
        await interaction.response.defer()

        my_poll = discord.Poll(
            question="Who's the chameleon? 🦎", 
            duration=timedelta(hours=hours)
        )

        response = (
            supabase.table("users")
            .select("userid")
            .eq("gameid", gameid)
            .execute()
        )
        
        if len(response.data) > 10:
            await interaction.followup.send("Can't create a poll with more than 10 choices! (Too many players)")
            return
        
        for entry in response.data:
            userid = entry['userid']
            user = bot.get_user(userid)
            if not user:
                user = await bot.fetch_user(userid)
            my_poll.add_answer(text=user.display_name)

        await interaction.followup.send(poll=my_poll)

        message = await interaction.original_response()

        response = (
            supabase.table("games")
            .update({"poll_id": message.id})
            .eq("id", gameid)
            .execute()
        )
    
    @app_commands.command(name="close", description="Close an existing voting poll.")
    async def closepoll_command(self, interaction: discord.Interaction):
        response = (
            supabase.table("games")
            .select("id, poll_id")
            .eq("host", interaction.user.id)
            .execute()
        )

        if not response.data:
            await interaction.response.send_message("No existing poll to close.",ephemeral=True)
            return
        
        gameid = response.data[0]['id']
        poll_id = response.data[0]['poll_id']

        if not poll_id:
            await interaction.response.send_message("No existing poll to close.",ephemeral=True)
            return
        
        try:
            message = await interaction.channel.fetch_message(int(poll_id))
        except:
            await interaction.response.send_message("An error occurred.", ephemeral=True)
            return

        if not message.poll:            
            await interaction.response.send_message("An error occurred.", ephemeral=True)
            return
        
        await message.end_poll()

        response = (
            supabase.table("games")
            .update({"poll_id": None})
            .eq("id", gameid)
            .execute()
        )

        await interaction.response.send_message("Poll closed.", ephemeral=True)
        await interaction.delete_original_response()


bot.tree.add_command(StartGroup())
bot.tree.add_command(EndGroup())
bot.tree.add_command(PollGroup())

@bot.command()
@commands.is_owner()
async def sync(ctx):
    await ctx.send(f"Syncing...")
    try:
        synced = await bot.tree.sync()
        await ctx.send(f"Synced {len(synced)} commands.")
    except Exception as e:
        print(f"Error syncing commands: {e}")

bot.run(token, log_handler=handler, log_level=logging.DEBUG)