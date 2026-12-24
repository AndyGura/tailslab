import { BehaviorSubject } from 'rxjs';

// View → More Decimals (the general setting `more_decimals`, loaded and saved by MainService): the calculated values
// the editors show (fmt of the car spec editors, the curve editor's readouts) get MORE_DECIMALS more digits
export const MORE_DECIMALS = 2;

export const moreDecimals$ = new BehaviorSubject<boolean>(false);

export const extraDecimals = (): number => (moreDecimals$.value ? MORE_DECIMALS : 0);
