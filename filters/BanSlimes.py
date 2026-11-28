# Feel free to modify and use this filter however you wish. If you do,
# please give credit to SethBling.
# http://youtube.com/SethBling


from pymclevel.pynbt import TAG_Long
import log

# This mimics some of the functionality from the Java Random class.
# Java Random source code can be found here: http://developer.classpath.org/doc/java/util/Random-source.html
class Random:
	def __init__(self, rand_seed):
		self.setSeed(rand_seed)

	def setSeed(self, rand_seed):
		self.rand_seed = (rand_seed ^ 0x5DEECE66D) & ((1 << 48) - 1)
		
	def next(self, bits):
		self.rand_seed = int(self.rand_seed * 0x5DEECE66D + 0xB) & ((1 << 48) - 1)
		return int(self.rand_seed >> (48 - bits))

	def nextInt(self, n):
		while True:
			bits = self.next(31)
			val = bits % n
			if int(bits - val + (n-1)) >= 0:
				break
			
		return val

# Algorithm found here: http://www.minecraftforum.net/topic/397835-find-slime-spawning-chunks-125/
def slimeChunk(seed, x, z):
	rand_seed = int(seed) + int(x * x * 0x4c1906) + int(x * 0x5ac0db) + int(z * z) * 0x4307a7 + int(z * 0x5f24f) ^ 0x3ad8025f
	r = Random(rand_seed)
	i = r.nextInt(10)
	return i == 0
	
def goodSeed(box, seed):
	minx = int(box.minx/16)*16
	minz = int(box.minz/16)*16

	for x in range(minx, box.maxx, 16):
		for z in range(minz, box.maxz, 16):
			if slimeChunk(seed, x, z):
				return False
				
	
	return True

inputs = (
	("Max Seed", 100000),
)

def perform(level, box, options):
	for seed in range(options["Max Seed"]):
		if goodSeed(box, int(seed)):
			level.root_tag["Data"]["RandomSeed"] = TAG_Long(seed)
			log.trace("Found good seed: " + str(seed))
			return
	
	log.trace("Didn't find good seed")