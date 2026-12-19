def total(cents, member):
    if member and cents >= 10000:
        return cents - cents // 10
    return cents
