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
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
import asyncio

load_dotenv()

token = os.getenv('DISCORD_TOKEN')

url: str = os.getenv("SUPABASE_URL")
key: str = os.getenv("SUPABASE_KEY")
supabase: Client = create_client(url, key)

handler = logging.StreamHandler()
intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix='/',intents=intents)

# for testing
try:
    guild = discord.Object(id=os.getenv('GUILD_ID'))
except:
    guild = None

if __name__ == "__main__": 
    health_host = os.getenv("HEALTHCHECK_HOST", "0.0.0.0")
    health_port = int(os.getenv("PORT", os.getenv("HEALTHCHECK_PORT", "8080")))


class HealthcheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/", "/healthz"):
            self.send_response(200)
            self.send_header("Content-type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"ok")
            return

        self.send_response(404)
        self.end_headers()

    def log_message(self, format, *args):
        return


def start_healthcheck_server():
    server = HTTPServer((health_host, health_port), HealthcheckHandler)
    server.serve_forever()

def parse_txt_file(filename):
    with open(filename, 'r', encoding='utf-8') as f:
        content = f.read()
        words = re.split(r',\s*', content)
        words = [word.strip() for word in words if word.strip()]
        return words

def parse_txt_file2(filename):
    with open(filename, 'r') as f:
        return f.read().splitlines()

try:
    words = parse_txt_file("wordlist_private.txt")
except:
    words = parse_txt_file("wordlist_example.txt")

wordlists = [words, parse_txt_file2("pictionary.txt")]

turn_phrases = ["you're up!","your go!","it's time!","👏 go go go!", "let's get this moving!","your word!","your turn!","what's your word?"]

@bot.event
async def on_ready():
    print(f"We are ready to go in, {bot.user.name}")

    try:
        synced = await bot.tree.sync(guild=guild)
        print(f"Synced {len(synced)} commands to guild {guild.id}")
    except Exception as e:
        print(f"Error syncing commands: {e}")

class MyView(discord.ui.View):
    def __init__(self, rounds=int, chameleon_count=int|None, minimum=int, maximum=int):
        super().__init__()
        self.selected_players = None
        self.wordlist = 0
        self.rounds = rounds
        self.chameleon_count = chameleon_count
        self.minimum = minimum
        self.maximum = maximum

    @discord.ui.select(cls=UserSelect, min_values=1, max_values=25, placeholder="Select players")
    async def select_callback(self, interaction, select):
        self.selected_players = select.values
        await interaction.response.defer()
    
    @discord.ui.select(options=[discord.SelectOption(label="Default", value=0), discord.SelectOption(label="Pictionary", value=1)], min_values=1, max_values=1, placeholder="Select a wordlist")
    async def select2_callback(self, interaction, select):
        self.wordlist = int(select.values[0])
        await interaction.response.defer()
    
    @discord.ui.button(label="Start the game!", style=discord.ButtonStyle.primary)
    async def start_callback(self, interaction, button):        
        players = self.selected_players or []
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
            
            await interaction.followup.send(f"{result} cannot be dm'd by the bot. (The bot does not share servers with them, or the user's dms are closed.)",ephemeral=True)
            return
        
        wordlist = wordlists[self.wordlist]
        word = random.choice(wordlist)

        response = (
            supabase.table("games")
            .insert({"host": interaction.user.id, "word": word, "round": 1, "total_rounds": self.rounds, "turn": players[0].id})
            .execute()
        )

        gameid = response.data[0]['id']

        if mystery:
            await interaction.followup.send(f"""{interaction.user.display_name} has started a *👻 mystery game 👻* with {self.minimum} to {self.maximum} chameleons
Order of play: {all_mentions}
-# GameID: {gameid}

===============
# Round 1/{self.rounds}
===============

{players[0].mention}, {random.choice(turn_phrases)}

-# Use `/play` to play your word.""")
        else:
            if count > 1:
                thing = "chameleons"
            else:
                thing = "chameleon"
            
            await interaction.followup.send(f"""{interaction.user.display_name} has started a new game with {count} {thing}
Order of play: {all_mentions}
-# GameID: {gameid}

===============
# Round 1/{self.rounds}
===============

{players[0].mention}, {random.choice(turn_phrases)}

-# Use `/play` to play your word.""")

        chameleon = random.sample(players, count)
        
        for user in players:
            is_chameleon = (user in chameleon)
            if is_chameleon:
                if count > 1 or mystery:
                    prefix = "a"
                else:
                    prefix = "the"
                dm = await user.send(f"""__**{interaction.user.display_name}'s game**__
-# GameID: {gameid}
You are {prefix} chameleon 🦎
Game status: **ongoing**""")
            else:
                dm = await user.send(f"""__**{interaction.user.display_name}'s game**__
-# GameID: {gameid}
The word is: {word}
Game status: **ongoing**""")
            
            try:
                response = (
                    supabase.table("users")
                    .insert({"userid": user.id, "gameid": gameid, "is_chameleon": is_chameleon, "dm_id": dm.id})
                    .execute()
                )
            except Exception as e:
                print(f"An error occurred: {e}")
    
    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.danger)
    async def cancel_callback(self, interaction, button):
        await interaction.response.defer()
        await interaction.delete_original_response()

class UnscrambleView(discord.ui.View):
    def __init__(self, rounds=int):
        super().__init__()
        self.selected_players = None
        self.wordlist = 0
        self.rounds = rounds

    @discord.ui.select(cls=UserSelect, min_values=1, max_values=25, placeholder="Select players")
    async def select_callback(self, interaction, select):
        self.selected_players = select.values
        await interaction.response.defer()
    
    @discord.ui.select(options=[discord.SelectOption(label="Default", value=0), discord.SelectOption(label="Pictionary", value=1)], min_values=1, max_values=1, placeholder="Select a wordlist")
    async def select2_callback(self, interaction, select):
        self.wordlist = int(select.values[0])
        await interaction.response.defer()
    
    @discord.ui.button(label="Start the game!", style=discord.ButtonStyle.primary)
    async def start_callback(self, interaction, button):        
        players = self.selected_players or []
        random.shuffle(players)

        if len(players) < 1:
            await interaction.response.send_message("Please select at least 1 player.", ephemeral=True)
            return

        for user in players:
            if user.bot:
                await interaction.response.send_message("Do not include bots in selected players.", ephemeral=True)
                return
        
        await interaction.response.defer()
        await interaction.delete_original_response()

        response = (
            supabase.table("unscramble-games")
            .select("word, id")
            .eq("host", interaction.user.id)
            .execute()
        )

        if response.data:
            # delete old game
            await finish_unscramble_game(interaction,response.data[0]['id'],"Host ended the game early",interaction.user.display_name)
        
        all_mentions = ' '.join([member.mention for member in players])
        
        wordlist = wordlists[self.wordlist]
        word: str = random.choice(wordlist)
        scrambled = scramble(word)


        embed = discord.Embed(
            title=f"Unscramble the Word - Round 1/{self.rounds}",
            description="*You have 45 seconds to guess the word.*\n*Use `/unscramble` to submit a guess.*",
            color=discord.Color.blue()
        )
        embed.add_field(name="Scrambled word", value=f"`{scrambled}`", inline=False)
        
        response = (
            supabase.table("unscramble-games")
            .insert({"host": interaction.user.id, "host_name": interaction.user.display_name, "word": word, "round": 1, "total_rounds": self.rounds, "wordlist": self.wordlist})
            .execute()
        )

        gameid = response.data[0]['id']

        response = (
            supabase.table("unscramble-summary")
            .insert({"gameid": gameid, "scrambled": scrambled, "word": word, "round": 1})
            .execute()
        )

        embed.set_footer(text=f"GameID: {gameid}")

        await interaction.followup.send(f"{interaction.user.display_name} has started a new game! {all_mentions}\n",embed=embed)

        for user in players:
            try:
                response = (
                    supabase.table("unscramble-users")
                    .insert({"userid": user.id, "gameid": gameid})
                    .execute()
                )
            except Exception as e:
                print(f"An error occurred: {e}")
        
        await asyncio.sleep(45)

        round = 1

        response = (
            supabase.table("unscramble-games")
            .select("round")
            .eq("id", gameid)
            .execute()
        )

        if not response:
            return
        
        if round != response.data[0]['round']:
            return
        
        embed = discord.Embed(
            description=f"No one guessed the word in time. The correct word was **{word}**.",
            color=discord.Color.red()
        )
        
        await interaction.followup.send(f"{interaction.user.display_name}'s game",embed=embed)

        for i in range(10):
            round += 1

            if round > self.rounds:
                await finish_unscramble_game(interaction,gameid,"All rounds of Unscramble the Word have been completed",interaction.user.display_name)
                return
            
            new_word = random.choice(wordlist)
            scrambled = scramble(new_word)

            embed = discord.Embed(
                title=f"Unscramble the Word - Round {round}/{self.rounds}",
                description="*You have 45 seconds to guess the word.*\n*Use `/unscramble` to submit a guess.*",
                color=discord.Color.blue()
            )
            embed.add_field(name="Scrambled word", value=f"`{scrambled}`", inline=False)
            embed.set_footer(text=f"GameID: {gameid}")
            
            response = (
                supabase.table("unscramble-games")
                .update({"word": new_word, "round": round})
                .eq("id", gameid)
                .execute()
            )

            response = (
                supabase.table("unscramble-summary")
                .insert({"gameid": gameid, "scrambled": scrambled, "word": new_word, "round": round})
                .execute()
            )

            await asyncio.sleep(5)

            await interaction.followup.send(f"{interaction.user.display_name}'s game",embed=embed)

            await asyncio.sleep(45)

            response = (
                supabase.table("unscramble-games")
                .select("round")
                .eq("id", gameid)
                .execute()
            )

            if not response:
                return
            
            if round != response.data[0]['round']:
                return

            embed = discord.Embed(
                description=f"No one guessed the word in time. The correct word was **{new_word}**.",
                color=discord.Color.red()
            )

            await interaction.followup.send(f"{interaction.user.display_name}'s game",embed=embed)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.danger)
    async def cancel_callback(self, interaction, button):
        await interaction.response.defer()
        await interaction.delete_original_response()

# @app_commands.guilds(discord.Object(id=guild.id))
@app_commands.allowed_installs(users=True)
@app_commands.allowed_contexts(private_channels=True)
class StartGroup(app_commands.Group, name="start"):
    @app_commands.command(name="game", description="Start Chameleon game on Discord.")
    @app_commands.describe(chameleon_count="Number of chameleons in the game (1-5)", rounds="Maximum number of rounds the game lasts. (Default: 2)")
    async def startgame_command(self, interaction: discord.Interaction, chameleon_count: int = 1, rounds: int = 2):
        if chameleon_count > 5:
            await interaction.response.send_message("Woah there! That's too many cold-blooded reptiles!",ephemeral=True)
            return
        
        if chameleon_count <= 0:
            await interaction.response.send_message(f"What? You can't have... {chameleon_count} chameleons...?",ephemeral=True)
            return
        
        if rounds > 5:
            await interaction.response.send_message("Can't have more than 5 rounds.",ephemeral=True)
            return
        
        if rounds <= 0:
            await interaction.response.send_message(f"What? You can't have... {rounds} rounds...?",ephemeral=True)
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

        await interaction.response.send_message(f"Selecting players for a {chameleon_count}-chameleon game...\nMaximum rounds: {rounds}",view=MyView(rounds=rounds,chameleon_count=chameleon_count),ephemeral=True)

    @app_commands.command(name="mystery-game", description="Start a game with a mystery number of chameleons.")
    @app_commands.describe(minimum="Minimum number of chameleons",maximum="Maximum number of chameleons",rounds="Maximum number of rounds the game lasts. (Default: 2)")
    async def startmysterygame_command(self, interaction: discord.Interaction, minimum: int, maximum: int, rounds: int = 2):
        if maximum <= minimum:
            await interaction.response.send_message("Minimum must be lower than the maximum.",ephemeral=True)
            return
        
        if maximum > 5:
            await interaction.response.send_message("Maximum must be lower than 5.",ephemeral=True)
            return

        if minimum <= 0 or maximum <= 0:
            await interaction.response.send_message("You can't do that.",ephemeral=True)
            return
        
        if rounds > 5:
            await interaction.response.send_message("Can't have more than 5 rounds.",ephemeral=True)
            return
        
        if rounds <= 0:
            await interaction.response.send_message(f"What? You can't have... {rounds} rounds...?",ephemeral=True)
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

        await interaction.response.send_message(f"Selecting players for chameleon game... ({minimum} to {maximum} chameleons)\nMaximum rounds: {rounds}",view=MyView(rounds=rounds,chameleon_count=None,minimum=minimum,maximum=maximum),ephemeral=True)
    
    @app_commands.command(name="unscramble-game", description="Race to unscramble a random word.")
    @app_commands.describe(rounds="Number of words to unscramble. (Default: 1)")
    async def startunscramblegame_command(self, interaction: discord.Interaction, rounds: int = 1):        
        if rounds > 10:
            await interaction.response.send_message("Can't have more than 10 rounds.",ephemeral=True)
            return
        
        if rounds <= 0:
            await interaction.response.send_message(f"What? You can't have... {rounds} rounds...?",ephemeral=True)
            return

        await interaction.response.send_message(f"Selecting players for an unscrambling game...\nRounds: {rounds}",view=UnscrambleView(rounds=rounds),ephemeral=True)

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
            .select("userid, is_chameleon, dm_id, guess")
            .eq("gameid", gameid)
            .execute()
        )
        
        users = []
        chameleon_mentions = []
        dm_ids = []
        guesses = {}
        ids_to_users = {}

        try:
            for entry in response.data:
                userid = entry['userid']
                is_chameleon = entry['is_chameleon']
                dm_id = entry['dm_id']
                guess = entry['guess']
                dm_ids.append(dm_id)

                if guess and len(guess) > 0:
                    guesses[userid] = guess

                user = bot.get_user(userid)
                if not user:
                    user = await bot.fetch_user(userid)
                if user:
                    users.append(user)
                    ids_to_users[userid] = user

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
        
        final_text = f"""Game ended! The word was: {word}
{result} 🦎🦎"""

        guesses_result = ""
        if len(guesses) > 0:
            for userid, guess in guesses.items():
                user = ids_to_users.get(userid)
                if user:
                    guesses_result += f"Chameleon {user.mention} guessed: {guess}\n"

        if guesses_result:
            final_text = f"{final_text}\n\n{guesses_result}"
        
        await interaction.followup.send(final_text)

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

        response = (
            supabase.table("played_words")
            .delete()
            .eq("gameid", gameid)
            .execute()
        )

        for i,dm_id in enumerate(dm_ids):
            channel = users[i].dm_channel
    
            if channel:
                try:
                    dm = await channel.fetch_message(int(dm_id))
                    # print(f"{dm_id} found")
                except discord.NotFound:
                    # print(f"{dm_id} not found")
                    continue
                except discord.Forbidden:
                    # print(f"{dm_id} forbidden")
                    continue
            else:
                # print(f"{dm_id} channel not found")
                continue
            
            if dm:
                new_text = dm.content.replace("\nGame status: **ongoing**","\nGame status: **ENDED**")
                await dm.edit(content=new_text)
        
        if poll_id:
            message = await interaction.channel.fetch_message(int(poll_id))

            if not message.poll:            
                return
            
            await message.end_poll()
    
    @app_commands.command(name="unscramble-game", description="End an existing unscramble game.")
    async def end_unscramble_command(self, interaction: discord.Interaction):
        response = (
            supabase.table("unscramble-games")
            .select("id,word,host_name")
            .eq("host", interaction.user.id)
            .execute()
        )

        if not response.data:
            await interaction.response.send_message("You are not currently hosting an ongoing game!",ephemeral=True)
            return
        
        await interaction.response.defer()
        await finish_unscramble_game(interaction,response.data[0]['id'],"Host ended the game early",interaction,response.data[0]['host_name'])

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
            await interaction.response.send_message("You already created a poll for this game. Use `/poll close` before creating a new poll.",ephemeral=True)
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

        await interaction.followup.send(f"-# GameID: {gameid}",poll=my_poll)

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

@app_commands.allowed_installs(users=True)
@app_commands.allowed_contexts(private_channels=True)
@bot.tree.command(name="play", description="Play a related word on your turn.")
@app_commands.describe(related_word="Your word related to the actual word.")
async def play_command(interaction: discord.Interaction, related_word: str, game_id: str = ""):
    if game_id == "":
        response = (
            supabase.table("users")
            .select("gameid")
            .eq("userid", interaction.user.id)
            .execute()
        )

        if not response.data:
            await interaction.response.send_message("You are not in any active Chameleon games. Use `/start game` or `/start mystery-game` to create a new game.", ephemeral=True)
            return
        
        if len(response.data) > 1:
            await interaction.response.send_message("You are in multiple games! Specify the GameID to `/play` on your turn.", ephemeral=True)
            return

        gameid = response.data[0]['gameid']
    else:
        gameid = game_id

    try:
        response = (
            supabase.table("games")
            .select("word, round, total_rounds, turn")
            .eq("id", gameid)
            .execute()
        )
    except:
        await interaction.response.send_message("Could not find a game with that ID.", ephemeral=True)
        return

    if not response.data:
        await interaction.response.send_message("Could not find a game with that ID.", ephemeral=True)
        return
    
    turn = response.data[0]['turn']
    word = response.data[0]['word']
    round = response.data[0]['round']
    total_rounds = response.data[0]['total_rounds']

    if round > total_rounds:
        await interaction.response.send_message("No more rounds remaining in this game.", ephemeral=True)
        return

    if interaction.user.id != int(turn):
        await interaction.response.send_message("It's not your turn!", ephemeral=True)
        return    

    response = (
        supabase.table("played_words")
        .select("*")
        .eq("gameid", gameid)
        .ilike("word", related_word)
        .execute()
    )

    if response.data:
        await interaction.response.send_message("Someone already played that word!", ephemeral=True)
        return

    await interaction.response.defer()
    
    response = (
        supabase.table("played_words")
        .insert({"userid": interaction.user.id, "gameid": gameid, "word": related_word})
        .execute()
    )

    await interaction.followup.send(f"{interaction.user.display_name} played: {related_word}")

    response = (
        supabase.table("users")
        .select("userid")
        .eq("gameid", gameid)
        .execute()
    )

    user_ids = []
    player_index: int

    for i,entry in enumerate(response.data):
        userid = entry['userid']
        user_ids.append(userid)
        if int(userid) == interaction.user.id:
            player_index = i
    
    if player_index == len(user_ids) - 1:
        new_round = round + 1
        new_turn = user_ids[0]
    else:
        new_round = round
        new_turn = user_ids[player_index+1]
    
    response = (
        supabase.table("games")
        .update({"round": new_round, "turn": new_turn})
        .eq("id", gameid)
        .execute()
    )
    
    if new_round > total_rounds:
        await interaction.followup.send(f"# All rounds completed!\nUse `/summarise` to get a summary of the game, `/poll create` to vote out the chameleon, or `/reveal` to reveal the chameleon.\n-# GameID: {gameid}")
        return
    
    if new_round > round:
        await interaction.followup.send(f"""===============
# Round {new_round}/{total_rounds}
===============
-# GameID: {gameid}""")

    user = bot.get_user(new_turn)
    if not user:
        user = await bot.fetch_user(new_turn)
    
    await interaction.followup.send(f"{user.mention}, {random.choice(turn_phrases)}\n\n-# Use `/play` to play your word.")    

@app_commands.allowed_installs(users=True)
@app_commands.allowed_contexts(private_channels=True)
@bot.tree.command(name="summarise", description="Summarise the words players have played in an on-going game.")
async def summarise_command(interaction: discord.Interaction, game_id: str = ""):
    await interaction.response.defer(ephemeral=True)
    
    if game_id == "":
        response = (
            supabase.table("users")
            .select("gameid")
            .eq("userid", interaction.user.id)
            .execute()
        )

        if not response.data:
            await interaction.followup.send("You are not in any active games. Use `/start game` or `/start mystery-game` to create a new game.", ephemeral=True)
            return
        
        if len(response.data) > 1:
            await interaction.followup.send("You are in multiple games! Specify the GameID to `/summarise` a specific game.", ephemeral=True)
            return

        gameid = response.data[0]['gameid']
    else:
        gameid = game_id

    try:
        response = (
            supabase.table("games")
            .select("round, total_rounds, turn")
            .eq("id", gameid)
            .execute()
        )
    except:
        await interaction.followup.send("Could not find a game with that ID.", ephemeral=True)
        return

    if not response.data:
        await interaction.followup.send("Could not find a game with that ID.", ephemeral=True)
        return
    
    turn = response.data[0]['turn']
    round = response.data[0]['round']
    total_rounds = response.data[0]['total_rounds']
    player_turn = ""

    response = (
        supabase.table("users")
        .select("userid")
        .eq("gameid", gameid)
        .execute()
    )

    user_names = []

    for entry in response.data:
        userid = entry['userid']
        user = bot.get_user(userid)
        if not user:
            user = await bot.fetch_user(userid)
        user_names.append(user.display_name)
        if int(userid) == int(turn):
            player_turn = user.display_name
    
    if round > total_rounds:
        player_turn = "(GAME OVER)"

    all_names = ', '.join(user_names)
    user_count = len(user_names)

    response = (
        supabase.table("played_words")
        .select("word")
        .eq("gameid", gameid)
        .execute()
    )

    all_words = []
    if response.data:
        i = 1
        this_round = 1
        for entry in response.data:
            word = entry['word']

            if len(all_words) < this_round:
                all_words.append([])
            
            all_words[this_round-1].append(word)
            
            i += 1
            if i > user_count:
                i = 1
                this_round += 1

    round_summary = ""
    for r,words in enumerate(all_words):
        round_summary = f"{round_summary}\n\n__**Round {r+1}**__"
        for i,word in enumerate(words):
            name = user_names[i]
            round_summary = f"{round_summary}\n{name}: {word}"
    
    await interaction.followup.send(f"""-# GameID: {gameid}
**Order of play**: {all_names}
**Total rounds**: {total_rounds}{round_summary}

**Current turn**: {player_turn}""")

@app_commands.allowed_installs(users=True)
@app_commands.allowed_contexts(private_channels=True)
@bot.tree.command(name="reveal", description="Reveal the chameleon (without revealing the word).")
async def reveal_command(interaction: discord.Interaction):
    response = (
        supabase.table("games")
        .select("id, round, total_rounds, chameleon_revealed")
        .eq("host", interaction.user.id)
        .execute()
    )
    
    if not response.data:
        await interaction.response.send_message("You are not currently hosting an ongoing game!",ephemeral=True)
        return
    
    gameid = response.data[0]['id']
    chameleon_revealed = response.data[0]['chameleon_revealed']

    if chameleon_revealed:
        await interaction.response.send_message("You already revealed the chameleon for this game!",ephemeral=True)
        return

    await interaction.response.defer()

    round = response.data[0]['round']
    total_rounds = response.data[0]['total_rounds']

    if round <= total_rounds:
        await interaction.followup.send("The game is still ongoing! You can only reveal the chameleon after all rounds are completed.", ephemeral=True)
        return
    
    response = (
        supabase.table("users")
        .select("userid")
        .eq("gameid", gameid)
        .eq("is_chameleon", True)
        .execute()
    )
        
    chameleon_mentions = []

    try:
        for entry in response.data:
            userid = entry['userid']

            user = bot.get_user(userid)
            if not user:
                user = await bot.fetch_user(userid)
            if user:
                chameleon_mentions.append(user.mention)
    except Exception as e:
        print({e})

    if len(chameleon_mentions) == 2:
        result = chameleon_mentions[0] + " and " + chameleon_mentions[1] + " were the chameleons!"
        chameleon_word = "chameleons"
    elif len(chameleon_mentions) > 1:
        result = ", ".join(chameleon_mentions[:-1]) + ", and " + chameleon_mentions[-1] + " were the chameleons!"
        chameleon_word = "chameleons"
    else:
        result = chameleon_mentions[0] + " was the chameleon!"
        chameleon_word = "chameleon"
    

    phrase = random.choice(["Turns out","Woah!","Looks like","Haha, fair dinkums!","Would you look at that...","I'm speechless...","Well, well, well...","Huh,","Indeed,"])
    phrase2 = random.choice(["It's not over yet!","The game is still on, though!","We've still got one more thing to do, though!","But we're not done just yet!","Wait up!","Hold on:"])
    await interaction.followup.send(f"""{phrase} {result} 🦎🦎
{phrase2} The {chameleon_word} can use their last chance to guess the word with `/guess`!""")
    
    response = (
        supabase.table("games")
        .update({"chameleon_revealed": True})
        .eq("id", gameid)
        .execute()
    )

@app_commands.allowed_installs(users=True)
@app_commands.allowed_contexts(private_channels=True)
@bot.tree.command(name="guess", description="Guess the word after being revealed as the chameleon.")
@app_commands.describe(word="Your guess for the word.")
async def guess_command(interaction: discord.Interaction, word: str, game_id: str = ""):
    if game_id == "":
        response = (
            supabase.table("users")
            .select("gameid")
            .eq("userid", interaction.user.id)
            .execute()
        )

        if not response.data:
            await interaction.response.send_message("You are not in any active Chameleon games. Use `/start game` or `/start mystery-game` to create a new game.", ephemeral=True)
            return
        
        if len(response.data) > 1:
            await interaction.response.send_message("You are in multiple games! Specify the GameID to `/play` on your turn.", ephemeral=True)
            return

        gameid = response.data[0]['gameid']
    else:
        gameid = game_id

    try:
        response = (
            supabase.table("games")
            .select("round, total_rounds, chameleon_revealed")
            .eq("id", gameid)
            .execute()
        )
    except:
        await interaction.response.send_message("Could not find a game with that ID.", ephemeral=True)
        return

    if not response.data:
        await interaction.response.send_message("Could not find a game with that ID.", ephemeral=True)
        return
    
    round = response.data[0]['round']
    total_rounds = response.data[0]['total_rounds']
    chameleon_revealed = response.data[0]['chameleon_revealed']

    if round <= total_rounds:
        await interaction.response.send_message("Wait for all rounds to finish first!", ephemeral=True)
        return
    
    if not chameleon_revealed:
        await interaction.response.send_message("The chameleon has not been revealed yet!", ephemeral=True)
        return

    response = (
        supabase.table("users")
        .select("is_chameleon, guess")
        .eq("gameid", gameid)
        .eq("userid", interaction.user.id)
        .execute()
    )
    
    if not response.data:
        await interaction.response.send_message("An error occurred.", ephemeral=True)
        return

    is_chameleon = response.data[0]['is_chameleon']
    guess = response.data[0]['guess']

    if not is_chameleon:
        await interaction.response.send_message("You are not a chameleon!", ephemeral=True)
        return
    
    if guess:
        verb = "changed their guess to"
    else:
        verb = "guessed"

    await interaction.response.send_message(f"""Chameleon {interaction.user.display_name} {verb}: {word}
If all chameleons have guessed, use `/end game` to end the game and reveal the word!""")
    
    response = (
        supabase.table("users")
        .update({"guess": word})
        .eq("gameid", gameid)
        .eq("userid", interaction.user.id)
        .execute()
    )

@app_commands.allowed_installs(users=True)
@app_commands.allowed_contexts(private_channels=True)
@bot.tree.command(name="unscramble", description="Guess the scrambled word.")
@app_commands.describe(word="Your guess for the word.")
async def unscramble_command(interaction: discord.Interaction, word: str, game_id: str = ""):
    if game_id == "":
        response = (
            supabase.table("unscramble-users")
            .select("gameid")
            .eq("userid", interaction.user.id)
            .execute()
        )

        if not response.data:
            await interaction.response.send_message("You are not in any active unscramble games. Use `/start unscramble-game` to create a new game.", ephemeral=True)
            return
        
        if len(response.data) > 1:
            await interaction.response.send_message("You are in multiple unscramble games! Specify the GameID to `/unscramble` on your turn.", ephemeral=True)
            return

        gameid = response.data[0]['gameid']
    else:
        gameid = game_id

    try:
        response = (
            supabase.table("unscramble-games")
            .select("round, total_rounds, word, wordlist")
            .eq("id", gameid)
            .execute()
        )
    except:
        await interaction.response.send_message("Could not find a game with that ID.", ephemeral=True)
        return

    if not response.data:
        await interaction.response.send_message("Could not find a game with that ID.", ephemeral=True)
        return
    
    round = response.data[0]['round']
    total_rounds = response.data[0]['total_rounds']
    real_word = response.data[0]['word']
    wordlist = wordlists[response.data[0]['wordlist']]

    response = (
        supabase.table("unscramble-users")
        .select("wins")
        .eq("gameid", gameid)
        .eq("userid", interaction.user.id)
        .execute()
    )

    wins = int(response.data[0]['wins'])
    
    if not response.data:
        await interaction.response.send_message("An error occurred.", ephemeral=True)
        return
    
    if real_word.lower() != word.lower():
        phrase = random.choice(["INCORRECT!","WRONG!","NOT EVEN CLOSE!","NOPE!","Indeed, that's... WRONG!","❌❌❌ \*loud incorrect buzzer*"])
        await interaction.response.send_message(f"{interaction.user.display_name} guessed the word: {word}. {phrase}")
        return
    
    response = (
        supabase.table("unscramble-games")
        .select("host_name, round")
        .eq("id", gameid)
        .execute()
    )

    if not response:
        return
    
    if round != response.data[0]['round']:
        return
    
    host_name = response.data[0]['host_name']
    
    await interaction.response.send_message(f"""Yes, the word was: **{real_word}!** {interaction.user.display_name} wins the round! 🎉🎉🎉""")
    
    response = (
        supabase.table("unscramble-users")
        .update({"wins": wins + 1})
        .eq("gameid", gameid)
        .eq("userid", interaction.user.id)
        .execute()
    )

    response = (
        supabase.table("unscramble-summary")
        .update({"solved_by": interaction.user.display_name})
        .eq("round", round)
        .eq("gameid",gameid)
        .execute()
    )

    for i in range(10):
        round += 1

        if round > total_rounds:
            await finish_unscramble_game(interaction,gameid,"All rounds of Unscramble the Word have been completed",host_name)
            return
        
        new_word: str = random.choice(wordlist)
        scrambled = scramble(new_word)

        embed = discord.Embed(
            title=f"Unscramble the Word - Round {round}/{total_rounds}",
            description="*You have 45 seconds to guess the word.*\n*Use `/unscramble` to submit a guess.*",
            color=discord.Color.blue()
        )
        embed.add_field(name="Scrambled word", value=f"`{scrambled}`", inline=False)
        embed.set_footer(text=f"GameID: {gameid}")
        
        response = (
            supabase.table("unscramble-games")
            .update({"word": new_word, "round": round})
            .eq("id", gameid)
            .execute()
        )

        response = (
            supabase.table("unscramble-summary")
            .insert({"gameid": gameid, "scrambled": scrambled, "word": new_word, "round": round})
            .execute()
        )

        await interaction.followup.send(f"{host_name}'s game",embed=embed)

        await asyncio.sleep(45)

        response = (
            supabase.table("unscramble-games")
            .select("round")
            .eq("id", gameid)
            .execute()
        )

        if not response:
            return
        
        if round != response.data[0]['round']:
            return

        embed = discord.Embed(
            description=f"No one guessed the word in time. The correct word was **{new_word}**.",
            color=discord.Color.red()
        )

        await interaction.followup.send(f"{host_name}'s game",embed=embed)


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

def scramble(word: str):
    word2 = word.replace(" ","").lower()
    spaces = word.count(" ")
    for i in range(1,10000):
        scrambled = ''.join(random.sample(word2, len(word2)))
        word3 = scrambled[1:-1] + " " * spaces
        scrambled = scrambled[0] + ''.join(random.sample(word3, len(word3))) + scrambled[-1]
        if scrambled.lower() != word.lower() and "  " not in scrambled:
            return scrambled
    return scrambled

async def finish_unscramble_game(interaction: discord.Interaction, gameid: str, reason: str, host_name: str):
    response = (
        supabase.table("unscramble-summary")
        .select("scrambled, word, solved_by")
        .eq("gameid", gameid)
        .execute()
    )
    game_summary = ""
    for entry in response.data:
        scrambled = entry['scrambled']
        word = entry['word']
        solved_by = entry['solved_by']

        if solved_by == None or solved_by == "":
            game_summary += f"`{scrambled}` ⇒ `{word}` (timed out) \n"
        else:
            game_summary += f"`{scrambled}` ⇒ `{word}` ({solved_by}) \n"
            
    response = (
        supabase.table("unscramble-users")
        .select("userid, wins")
        .eq("gameid", gameid)
        .execute()
    )
    user_wins = ""
    for entry in response.data:
        userid = entry['userid']
        wins = entry['wins']

        user = bot.get_user(userid)
        if not user:
            user = await bot.fetch_user(userid)
        if user:
            user_wins += f"{user.display_name}: {wins}\n"
    embed = discord.Embed(
        title=f"GAME OVER!",
        description=f"*{reason}*",
        color=discord.Color.purple()
    )
    embed.add_field(name="Summary", value=f"{game_summary}", inline=False)
    embed.add_field(name="Total wins", value=f"{user_wins}", inline=False)

    await interaction.followup.send(f"{host_name}'s game",embed=embed)
    response = (
        supabase.table("unscramble-games")
        .delete()
        .eq("host", interaction.user.id)
        .execute()
    )
    response = (
        supabase.table("unscramble-users")
        .delete()
        .eq("gameid", gameid)
        .execute()
    )
    response = (
        supabase.table("unscramble-summary")
        .delete()
        .eq("gameid", gameid)
        .execute()
    )

if __name__ == "__main__": 
    Thread(target=start_healthcheck_server, daemon=True).start()
    bot.run(token, log_handler=handler, log_level=logging.DEBUG)